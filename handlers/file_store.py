"""Independent File Store: private DB channel, deep links, customizable messages/buttons."""
import asyncio, json, secrets, re
from datetime import datetime, timedelta, timezone
from html import escape
from aiogram import F, Router, Bot
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from database import Database
from keyboards.admin_keyboard import HOME, kb
from utils.helpers import show, esc

router=Router()

DEFAULTS={
 'fs_msg_start':'<b>Welcome to File Store</b>\nSend a valid file link to receive your file.',
 'fs_msg_processing':'⏳ <b>Preparing your file...</b>',
 'fs_msg_delivered':'<b>File delivered successfully</b>\n📄 {file_name}\n📥 Downloads: {downloads}',
 'fs_msg_invalid':'❌ This file link is invalid.',
 'fs_msg_expired':'⌛ This file link has expired.',
 'fs_msg_force':'🔒 Please join all required channels to access this file.',
 'fs_msg_banned':'⛔ You are not allowed to use this File Store.',
 'fs_msg_limit':'⚠️ This file has reached its download limit.',
 'fs_msg_deleted':'🗑 This file was automatically deleted.',
 'fs_btn_join':'📢 Join Channel', 'fs_btn_check':'✅ I Joined',
 'fs_btn_download':'📥 Download File', 'fs_btn_back':'⬅️ Back',
 'fs_btn_share':'🔗 Share File', 'fs_btn_upload':'➕ Upload File',
 'fs_btn_users':'👥 Users', 'fs_btn_stats':'📊 Statistics',
 'fs_btn_channels':'📢 Force-Subscribe Channels', 'fs_btn_settings':'⚙️ File Settings',
 'fs_btn_messages':'💬 Message Customizer', 'fs_btn_buttons':'🔘 Button Customizer',
 'fs_btn_db':'🗄 Set DB Channel', 'fs_btn_broadcast':'📣 Broadcast',
 'fs_btn_ban':'🚫 Ban User', 'fs_btn_unban':'♻️ Unban User', 'fs_btn_quality_preview':'👁 Preview Quality Post',
 'fs_btn_custom_layout':'Custom Buttons', 'fs_btn_custom_row':'Buttons per row',
 'fs_custom_buttons':'', 'fs_custom_row':'1', 'fs_force_sub':'0', 'fs_auto_delete':'0',
 'fs_link_expiry':'0', 'fs_download_limit':'0', 'fs_protect':'0',
 'fs_db_channel':'', 'fs_auto_mode':'0', 'fs_quality_template':'<b>{anime}</b>\nSeason {season} · Episode {episode}\nAudio: {audio}\nQualities: {qualities}',
 'fs_quality_button_480':'📥 480p','fs_quality_button_720':'📥 720p','fs_quality_button_1080':'📥 1080p','fs_quality_button_2160':'📥 2160p',
 'fs_quality_locked_480':'⏳ 480p','fs_quality_locked_720':'⏳ 720p','fs_quality_locked_1080':'⏳ 1080p','fs_quality_locked_2160':'⏳ 2160p',
 'fs_quality_row_width':'2', 'fs_quality_preview_button':'👁 Preview', 'fs_quality_finish_button':'✅ Finish', 'fs_btn_poster':'🖼 Save Next Poster'
}
MESSAGES=['fs_msg_start','fs_msg_processing','fs_msg_delivered','fs_msg_invalid','fs_msg_expired','fs_msg_force','fs_msg_banned','fs_msg_limit','fs_msg_deleted']
BUTTONS=[k for k in DEFAULTS if k.startswith('fs_btn_')]
SETTINGS=['fs_auto_delete','fs_link_expiry','fs_download_limit','fs_protect','fs_force_sub','fs_auto_mode','fs_quality_row_width','fs_quality_template','fs_custom_buttons','fs_custom_row']

class Input(StatesGroup): value=State()
class Upload(StatesGroup): waiting=State()
class Broadcast(StatesGroup): text=State()

async def setting(db,key): return await db.get_setting(key,DEFAULTS.get(key,''))
async def msg_text(db,key,**values):
    t=await setting(db,key)
    for k,v in values.items(): t=t.replace('{'+k+'}',str(v))
    return t
async def db_channel(db):
    raw=await setting(db,'fs_db_channel')
    try: return int(raw)
    except: return None
async def get_bot_link(bot,token):
    me=await bot.get_me(); return f'https://t.me/{me.username}?start=file_{token}'

async def admin_panel(db):
    get=lambda k: setting(db,k)
    return kb([(await get('fs_btn_messages'),'fs:messages'),(await get('fs_btn_buttons'),'fs:buttons')],
              [(await get('fs_btn_settings'),'fs:settings'),(await get('fs_btn_channels'),'fs:channels')],
              [(await get('fs_btn_db'),'fs:setdb'),(await get('fs_btn_upload'),'fs:upload')],
              [(await get('fs_btn_users'),'fs:users'),(await get('fs_btn_stats'),'fs:stats')],
              [(await get('fs_btn_broadcast'),'fs:broadcast')], [('📌 Save Channel Post Template','q:save_template')], [(await get('fs_btn_poster'),'q:poster'),(await get('fs_btn_quality_preview'),'q:template_preview')],[HOME])

async def render_admin_panel(target, db: Database, state: FSMContext | None = None):
    if state is not None:
        await state.clear()
    panel = await admin_panel(db)
    title = '<b>📁 File Store Admin Panel</b>\nChoose a section. All messages and button labels are editable.'
    if isinstance(target, CallbackQuery):
        await target.answer()
        await show(target, title, panel)
    else:
        await target.answer(title, reply_markup=panel)


@router.message(Command('filestore'))
async def open_panel_command(message: Message, db: Database, state: FSMContext):
    await render_admin_panel(message, db, state)


@router.callback_query(F.data.in_({'m:file_store', 'fs:panel'}))
async def open_panel(cb:CallbackQuery,db:Database,state:FSMContext):
    await render_admin_panel(cb, db, state)

@router.callback_query(F.data=='fs:messages')
async def messages_menu(cb:CallbackQuery):
    rows=[]
    for k in MESSAGES: rows.append([(k.replace('fs_msg_','').replace('_',' ').title(),f'fs:edit:{k}')])
    rows.append([('⬅️ File Store','m:file_store'),HOME]); await cb.answer(); await show(cb,'<b>💬 Message Customizer</b>\nChoose a message to edit. HTML formatting and placeholders are supported.',kb(*rows))

@router.callback_query(F.data=='fs:buttons')
async def buttons_menu(cb:CallbackQuery,db:Database):
    rows=[]
    for k in BUTTONS: rows.append([(k.replace('fs_btn_','').replace('_',' ').title(),f'fs:edit:{k}')])
    rows += [[(await setting(db,'fs_btn_custom_layout'),'fs:edit:fs_custom_buttons'),(await setting(db,'fs_btn_custom_row')+' / row','fs:edit:fs_custom_row')], [('Quality Button Layout','fs:qualitybuttons')], [('⬅️ File Store','m:file_store'),HOME]]
    await cb.answer(); await show(cb,'<b>🔘 Button Customizer</b>\nEdit every button label and add custom URL buttons.',kb(*rows))

@router.callback_query(F.data=='fs:settings')
async def settings_menu(cb:CallbackQuery,db:Database):
    labels={'fs_auto_delete':'Auto-delete minutes','fs_link_expiry':'Link expiry minutes','fs_download_limit':'Download limit','fs_protect':'Protect content (0/1)','fs_force_sub':'Force subscribe (0/1)','fs_auto_mode':'Quality Post Auto Mode (0/1)','fs_quality_row_width':'Quality buttons per row (1-4)','fs_quality_template':'Quality post template'}
    rows=[]; lines=[]
    for k,label in labels.items():
        val=await setting(db,k)
        if k in ('fs_force_sub','fs_protect','fs_auto_mode'):
            on=val=='1'; rows.append([(f'{"✅ ON" if on else "⬜ OFF"} · {label}',f'fs:toggle:{k}')])
        else:
            rows.append([(f'{label}: {val}',f'fs:edit:{k}')])
        display=('ON' if val=='1' else 'OFF') if k in ('fs_force_sub','fs_protect','fs_auto_mode') else esc(val)
        lines.append(f'{label}: <b>{display}</b>')
    rows.append([('⬅️ File Store','m:file_store'),HOME]); await cb.answer(); await show(cb,'<b>⚙️ File Settings</b>\n'+'\n'.join(lines),kb(*rows))

@router.callback_query(F.data=='fs:qualitybuttons')
async def quality_buttons(cb:CallbackQuery):
    rows=[]
    for q in ('480','720','1080','2160'):
        rows.append([(f'{q}p available text',f'fs:edit:fs_quality_button_{q}'),(f'{q}p locked text',f'fs:edit:fs_quality_locked_{q}')])
    rows.append([('Preview button text','fs:edit:fs_quality_preview_button'),('Finish button text','fs:edit:fs_quality_finish_button')]); rows.append([('⬅️ Back','fs:buttons'),HOME]); await cb.answer(); await show(cb,'<b>Quality Button Text</b>\nCustomize locked and ready button labels separately.',kb(*rows))

@router.callback_query(F.data.startswith('fs:toggle:'))
async def toggle_setting(cb:CallbackQuery,db:Database):
    key=cb.data.split(':',2)[2]
    if key not in ('fs_force_sub','fs_protect','fs_auto_mode'):
        await cb.answer('Invalid switch',show_alert=True); return
    current=await setting(db,key); value='0' if current=='1' else '1'
    await db.set_setting(key,value); await db.log(cb.from_user.id,'fs_toggle',f'{key}={value}')
    await settings_menu(cb,db)

@router.callback_query(F.data.startswith('fs:edit:'))
async def edit_setting(cb:CallbackQuery,state:FSMContext,db:Database):
    key=cb.data.split(':',2)[2]
    if key not in DEFAULTS: await cb.answer('Unknown setting',show_alert=True); return
    current=await setting(db,key); await state.set_state(Input.value); await state.update_data(key=key)
    await cb.answer(); await show(cb,f'<b>Edit {esc(key)}</b>\nCurrent value:\n<code>{esc(current)}</code>\n\nSend the new value. HTML is supported for message templates.',kb([('❌ Cancel','m:file_store')]))

@router.message(Input.value)
async def save_setting(message:Message,state:FSMContext,db:Database,bot:Bot):
    data=await state.get_data(); key=data.get('key'); value=message.text or ''
    if key=='__fs_add_channel':
        parts=value.split('|',2)
        if len(parts)!=3: await message.answer('Format: chat_id | title | join_url'); return
        try: cid=int(parts[0].strip())
        except: await message.answer('Invalid chat ID'); return
        try:
            me=await bot.get_me(); member=await bot.get_chat_member(cid,me.id)
            if member.status not in ('administrator','creator'): await message.answer('Bot must be admin in that force-subscribe channel.'); return
        except Exception as e: await message.answer(f'Could not verify channel: {esc(e)}'); return
        if not parts[2].strip().startswith(('https://','http://')): await message.answer('Join URL must start with https:// or http://'); return
        await db.fs_add_sub_channel(cid,parts[1].strip(),parts[2].strip()); await state.clear(); await message.answer('✅ Force-subscribe channel added.',reply_markup=await admin_panel(db)); return
    if key in ('__fs_banprompt','__fs_unbanprompt'):
        if not value.isdigit(): await message.answer('Send numeric user ID.'); return
        await db.fs_ban(int(value),key=='__fs_banprompt'); await state.clear(); await message.answer('✅ User updated.',reply_markup=await admin_panel(db)); return
    if not key or key not in DEFAULTS: await state.clear(); return
    if key=='fs_db_channel':
        try:
            cid=int(value.strip()); chat=await bot.get_chat(cid); me=await bot.get_me(); member=await bot.get_chat_member(cid,me.id)
            if chat.type!='channel' or getattr(chat,'username',None) or member.status not in ('administrator','creator') or (member.status=='administrator' and (not getattr(member,'can_post_messages',False) or not getattr(member,'can_delete_messages',False))):
                await message.answer('❌ Bot must be an admin of a channel with Post Messages permission.'); return
        except Exception as e: await message.answer(f'❌ Could not verify DB channel: {esc(e)}'); return
    if key.startswith('fs_btn_') or key.startswith('fs_quality_button_') or key.startswith('fs_quality_locked_') or key in ('fs_quality_preview_button','fs_quality_finish_button'):
        if len(value)>64: await message.answer('Button text must be 64 characters or fewer.'); return
    if key=='fs_quality_template' and len(value)>900: await message.answer('Quality Post template must be 900 characters or fewer so it also works with a poster photo.'); return
    if len(value)>3500: await message.answer('Value is too long. Maximum 3500 characters.'); return
    if key in ('fs_auto_delete','fs_link_expiry','fs_download_limit','fs_force_sub','fs_protect','fs_auto_mode','fs_custom_row','fs_quality_row_width'):
        try: n=int(value)
        except: await message.answer('Please send a number.'); return
        if key in ('fs_force_sub','fs_protect','fs_auto_mode') and n not in (0,1): await message.answer('Use 0 or 1.'); return
        if key in ('fs_custom_row','fs_quality_row_width') and n not in range(1,5): await message.answer('Use a value from 1 to 4.'); return
        if n<0: await message.answer('Use 0 or a positive number.'); return
    await db.set_setting(key,value); await db.log(message.from_user.id,'fs_setting',key)
    await state.clear(); await message.answer(f'✅ Saved <code>{esc(key)}</code>.',reply_markup=await admin_panel(db))

@router.callback_query(F.data=='fs:setdb')
async def set_db(cb:CallbackQuery,state:FSMContext):
    await cb.answer(); await state.set_state(Input.value); await state.update_data(key='fs_db_channel')
    await show(cb,'Send the private DB channel ID (example: <code>-1001234567890</code>). Bot must be admin with Post Messages and Delete Messages.',kb([('Cancel','m:file_store')]))

@router.callback_query(F.data=='fs:upload')
async def start_upload(cb:CallbackQuery,state:FSMContext):
    await cb.answer(); await state.set_state(Upload.waiting); await show(cb,'Send a file/video/document now. It will be stored in your private DB channel and a share link will be generated.',kb([('Cancel','m:file_store')]))

async def save_message_to_store(message:Message,db:Database,bot:Bot):
    target=await db_channel(db)
    if not target: raise ValueError('Set the private DB channel first.')
    if message.video: name=message.video.file_name or 'video.mp4'; size=message.video.file_size; mime='video/mp4'
    elif message.document: name=message.document.file_name or 'file'; size=message.document.file_size; mime=message.document.mime_type
    elif message.photo: name='photo.jpg'; size=message.photo[-1].file_size; mime='image/jpeg'
    else: raise ValueError('Send a video, document or photo.')
    copied=await bot.copy_message(target,message.chat.id,message.message_id)
    token=secrets.token_urlsafe(12)
    delete_min=int(await setting(db,'fs_auto_delete') or 0); expiry_min=int(await setting(db,'fs_link_expiry') or 0)
    now=datetime.now(timezone.utc)
    delete_at=(now+timedelta(minutes=delete_min)).strftime('%Y-%m-%d %H:%M:%S') if delete_min else None
    expires=(now+timedelta(minutes=expiry_min)).strftime('%Y-%m-%d %H:%M:%S') if expiry_min else None
    fid=await db.fs_add_file(token=token,db_chat_id=target,db_message_id=copied.message_id,file_name=name,file_size=size,mime_type=mime,caption=message.html_text if message.caption else '',max_downloads=int(await setting(db,'fs_download_limit') or 0) or None,protect_content=int(await setting(db,'fs_protect') or 0),expires_at=expires,delete_at=delete_at)
    return fid,token,name

@router.message(Upload.waiting,F.chat.type=='private')
async def upload_file(message:Message,state:FSMContext,db:Database,bot:Bot):
    try:
        fid,token,name=await save_message_to_store(message,db,bot); link=await get_bot_link(bot,token)
        await message.answer(f'✅ <b>File stored</b>\n📄 {esc(name)}\n\n🔗 <code>{link}</code>',reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=await setting(db,'fs_btn_download'),url=link)]]))
    except Exception as e: await message.answer(f'❌ {esc(e)}')
    await state.clear()

@router.message(CommandStart(deep_link=True))
async def deep_link(message:Message,command,db:Database,bot:Bot):
    payload=command.args or ''
    if not payload.startswith('file_'): return
    await db.fs_register_user(message.from_user); u=await db.fs_user(message.from_user.id)
    if u and u['banned']:
        await message.answer(await msg_text(db,'fs_msg_banned')); return
    token=payload[5:]; f=await db.fs_file(token)
    if not f: await message.answer(await msg_text(db,'fs_msg_invalid')); return
    now=datetime.now(timezone.utc)
    if f['expires_at'] and datetime.strptime(f['expires_at'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)<=now:
        await message.answer(await msg_text(db,'fs_msg_expired')); return
    if f['max_downloads'] and f['downloads']>=f['max_downloads']:
        await message.answer(await msg_text(db,'fs_msg_limit')); return
    if await setting(db,'fs_force_sub')=='1':
        channels=await db.fs_sub_channels(); missing=[]
        for ch in channels:
            try:
                member=await bot.get_chat_member(ch['chat_id'],message.from_user.id)
                if member.status in ('left','kicked'): missing.append(ch)
            except Exception: missing.append(ch)
        if missing:
            rows=[[InlineKeyboardButton(text=await setting(db,'fs_btn_join'),url=c['join_url'])] for c in missing]
            rows.append([InlineKeyboardButton(text=await setting(db,'fs_btn_check'),callback_data=f'fs:check:{token}')])
            await message.answer(await msg_text(db,'fs_msg_force'),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)); return
    await message.answer(await msg_text(db,'fs_msg_processing'))
    try:
        await bot.copy_message(message.chat.id,f['db_chat_id'],f['db_message_id'],protect_content=bool(f['protect_content']))
        await db.fs_inc_download(f['id'],message.from_user.id)
        await message.answer(await msg_text(db,'fs_msg_delivered',file_name=esc(f['file_name']),downloads=f['downloads']+1),reply_markup=await custom_file_buttons(db,token,bot))
    except Exception as e: await message.answer(f'❌ Could not deliver this file: {esc(e)}')

async def custom_file_buttons(db,token,bot):
    link=await get_bot_link(bot,token)
    from urllib.parse import quote
    rows=[[InlineKeyboardButton(text=await setting(db,'fs_btn_share'),url=f'https://t.me/share/url?url={quote(link,safe="")}')]]
    raw=await setting(db,'fs_custom_buttons')
    width=max(1,min(4,int(await setting(db,'fs_custom_row') or 1)))
    custom=[]
    for line in raw.splitlines():
        parts=line.split('|',1)
        if len(parts)==2 and parts[0].strip() and parts[1].strip() and parts[1].strip().startswith(('https://','http://','tg://')): custom.append(InlineKeyboardButton(text=parts[0].strip()[:64],url=parts[1].strip()))
    for i in range(0,len(custom),width): rows.append(custom[i:i+width])
    return InlineKeyboardMarkup(inline_keyboard=rows)

@router.callback_query(F.data.startswith('fs:check:'))
async def check_join(cb:CallbackQuery,db:Database,bot:Bot):
    token=cb.data.split(':',2)[2]; chans=await db.fs_sub_channels(); missing=[]
    for c in chans:
        try:
            m=await bot.get_chat_member(c['chat_id'],cb.from_user.id)
            if m.status in ('left','kicked'): missing.append(c)
        except: missing.append(c)
    if missing: await cb.answer('Please join all channels first.',show_alert=True); return
    u=await db.fs_user(cb.from_user.id)
    if u and u['banned']: await cb.answer('You are banned from this File Store.',show_alert=True); return
    f=await db.fs_file(token)
    if not f: await cb.answer('This link is invalid.',show_alert=True); return
    if f['max_downloads'] and f['downloads']>=f['max_downloads']:
        await cb.answer('Download limit reached.',show_alert=True); return
    if f['expires_at'] and datetime.strptime(f['expires_at'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)<=datetime.now(timezone.utc):
        await cb.answer('This link has expired.',show_alert=True); return
    await cb.answer('Membership verified.')
    try:
        await bot.copy_message(cb.from_user.id,f['db_chat_id'],f['db_message_id'],protect_content=bool(f['protect_content']))
        await db.fs_inc_download(f['id'],cb.from_user.id)
        await bot.send_message(cb.from_user.id,await msg_text(db,'fs_msg_delivered',file_name=esc(f['file_name']),downloads=f['downloads']+1),reply_markup=await custom_file_buttons(db,token,bot))
    except Exception as e: await bot.send_message(cb.from_user.id,f'❌ Could not deliver this file: {esc(e)}')

@router.callback_query(F.data=='fs:channels')
async def channels_menu(cb:CallbackQuery,db:Database):
    chans=await db.fs_sub_channels(); rows=[[ (f'🗑 {c["title"]}',f'fs:chrm:{c["chat_id"]}') ] for c in chans]
    rows += [[('➕ Add channel','fs:chadd')],[('⬅️ File Store','m:file_store'),HOME]]
    await cb.answer(); await show(cb,'<b>Force-Subscribe Channels</b>\nAdd channel using: <code>chat_id | title | join_url</code>',kb(*rows))

@router.callback_query(F.data=='fs:chadd')
async def add_channel_prompt(cb:CallbackQuery,state:FSMContext):
    await cb.answer(); await state.set_state(Input.value); await state.update_data(key='__fs_add_channel')
    await show(cb,'Send: <code>-1001234567890 | Channel Name | https://t.me/channel</code>',kb([('Cancel','fs:channels')]))

# Extend the common setting input handler for force-sub channel creation via a message handler before generic settings route.
@router.callback_query(F.data.startswith('fs:chrm:'))
async def remove_channel(cb:CallbackQuery,db:Database):
    cid=int(cb.data.split(':')[2]); await db.fs_remove_sub_channel(cid); await channels_menu(cb,db)

@router.callback_query(F.data=='fs:users')
async def users_menu(cb:CallbackQuery,db:Database):
    users=await db.fs_users(); rows=[]
    for u in users[:30]: rows.append([(f'{"🚫" if u["banned"] else "👤"} {u["first_name"] or u["user_id"]} · {u["user_id"]}',f'fs:user:{u["user_id"]}')])
    rows.append([(await setting(db,'fs_btn_ban'),'fs:banprompt'),(await setting(db,'fs_btn_unban'),'fs:unbanprompt')]); rows.append([(await setting(db,'fs_btn_back'),'m:file_store'),HOME])
    await cb.answer(); await show(cb,f'<b>Users: {len(users)}</b>',kb(*rows))

@router.callback_query(F.data.startswith('fs:user:'))
async def user_actions(cb:CallbackQuery,db:Database):
    uid=int(cb.data.split(':')[2]); await cb.answer(); await show(cb,f'User <code>{uid}</code>',kb([(await setting(db,'fs_btn_ban'),f'fs:ban:{uid}'),(await setting(db,'fs_btn_unban'),f'fs:unban:{uid}')],[(await setting(db,'fs_btn_back'),'fs:users')]))
@router.callback_query(F.data.startswith('fs:ban:')|F.data.startswith('fs:unban:'))
async def ban_user(cb:CallbackQuery,db:Database):
    p=cb.data.split(':'); uid=int(p[2]); await db.fs_ban(uid,p[1]=='ban'); await users_menu(cb,db)
@router.callback_query((F.data=='fs:banprompt') | (F.data=='fs:unbanprompt'))
async def ban_prompt(cb:CallbackQuery,state:FSMContext):
    await cb.answer(); await state.set_state(Input.value); await state.update_data(key='__fs_'+cb.data.split(':')[1]); await show(cb,'Send numeric Telegram user ID.',kb([('Cancel','fs:users')]))

@router.callback_query(F.data=='fs:stats')
async def stats(cb:CallbackQuery,db:Database):
    s=await db.fs_stats(); top='\n'.join(f'• {esc(x["file_name"])} — {x["downloads"]}' for x in s['top']) or '—'
    await cb.answer(); await show(cb,f'<b>📊 File Store Statistics</b>\nUsers: {s["users"]}\nFiles: {s["files"]}\nDownloads: {s["downloads"]}\n\n<b>Top files</b>\n{top}',kb([('⬅️ File Store','m:file_store'),HOME]))

@router.callback_query(F.data=='fs:broadcast')
async def broadcast_prompt(cb:CallbackQuery,state:FSMContext):
    await cb.answer(); await state.set_state(Broadcast.text); await show(cb,'Send the broadcast message (HTML supported).',kb([('Cancel','m:file_store')]))
@router.message(Broadcast.text)
async def broadcast(message:Message,state:FSMContext,db:Database,bot:Bot):
    users=await db.fs_users(); ok=0
    for u in users:
        if u['banned']: continue
        try: await bot.send_message(u['user_id'],message.html_text or message.text); ok+=1
        except: pass
    await state.clear(); await message.answer(f'✅ Broadcast sent to {ok}/{len(users)} users.',reply_markup=await admin_panel(db))

async def cleanup_loop(bot:Bot,db:Database):
    while True:
        await asyncio.sleep(60)
        now=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        for f in await db.fs_expired_files(now):
            try: await bot.delete_message(f['db_chat_id'],f['db_message_id'])
            except: pass
            await db.fs_delete_file(f['id'])
