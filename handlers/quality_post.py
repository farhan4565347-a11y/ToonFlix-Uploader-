"""Template-based multi-quality episode publishing; legacy Video Manager remains untouched."""
import re, hashlib, json, asyncio
from html import escape
from aiogram import F, Router, Bot
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from database import Database
from keyboards.admin_keyboard import kb
from handlers.file_store import setting, db_channel, get_bot_link
from services.progress_service import ProgressService

router=Router()
QUALITIES=('480p','720p','1080p','2160p')
TEMPLATE_KEY='fs_quality_saved_post_template'

class Poster(StatesGroup): waiting=State()
class TemplateWait(StatesGroup): waiting=State()

def parse_meta(text):
    raw=text or ''
    qmatch=re.search(r'(?<!\d)(480|720|1080|2160)\s*p',raw,re.I)
    smatch=re.search(r'\bS(?:EASON)?\s*0*(\d+)\b',raw,re.I)
    ematch=re.search(r'\b(?:EP(?:ISODE)?|E)\s*[-_ ]?0*(\d+)\b',raw,re.I)
    if not qmatch or not ematch: return None
    quality=qmatch.group(1)+'p'; season=smatch.group(1) if smatch else '1'; episode=ematch.group(1)
    audio='SUB' if re.search(r'\bSUB\b|SUBBED',raw,re.I) else ('DUB' if re.search(r'\bDUB\b|DUBBED',raw,re.I) else 'Unknown')
    anime=raw
    anime=re.sub(r'<[^>]+>',' ',anime)
    anime=re.sub(r'\[[^\]]*(?:480|720|1080|2160)p[^\]]*\]',' ',anime,flags=re.I)
    anime=re.sub(r'\[[^\]]*(?:SUB|DUB)[^\]]*\]',' ',anime,flags=re.I)
    anime=re.sub(r'\[\s*S(?:EASON)?\s*0*\d+\s*\]',' ',anime,flags=re.I)
    anime=re.sub(r'\[\s*(?:EP|EPISODE|E)\s*[-_ ]?0*\d+\s*\]',' ',anime,flags=re.I)
    anime=re.sub(r'\b(?:480|720|1080|2160)p\b',' ',anime,flags=re.I)
    anime=re.sub(r'\b(?:SUBBED|DUBBED|SUB|DUB)\b',' ',anime,flags=re.I)
    anime=re.sub(r'\bS(?:EASON)?\s*0*\d+\b|\b(?:EP|EPISODE|E)\s*[-_ ]?0*\d+\b',' ',anime,flags=re.I)
    anime=re.sub(r'[|_]+',' ',anime); anime=re.sub(r'\s+\.(?:mp4|mkv|avi|mov|webm|m4v)$','',anime,flags=re.I)
    anime=re.sub(r'\s+',' ',anime).strip(' -[]()')
    if not anime: return None
    key='|'.join((anime.lower(),season,episode,audio.lower()))
    return {'anime':anime,'season':season,'episode':episode,'audio':audio,'quality':quality,'key':hashlib.sha1(key.encode()).hexdigest()[:24]}

async def post_markup(db,bot,post,files,finished=False):
    rows=[]; ready={f['quality']:f['token'] for f in files}
    for q in QUALITIES:
        if q in ready:
            label=(await setting(db,'fs_quality_button_'+q[:-1]))[:64]
            btn=InlineKeyboardButton(text=label,url=await get_bot_link(bot,ready[q]))
        elif not finished:
            label=(await setting(db,'fs_quality_locked_'+q[:-1]))[:64]
            btn=InlineKeyboardButton(text=label,callback_data='q:locked')
        else: continue
        rows.append(btn)
    width=max(1,min(4,int(await setting(db,'fs_quality_row_width') or 2)))
    grid=[rows[i:i+width] for i in range(0,len(rows),width)]
    if not finished:
        grid.append([InlineKeyboardButton(text=await setting(db,'fs_quality_preview_button'),callback_data=f'q:preview:{post["id"]}'),InlineKeyboardButton(text=await setting(db,'fs_quality_finish_button'),callback_data=f'q:finish:{post["id"]}')])
    return InlineKeyboardMarkup(inline_keyboard=grid)

def fill_template(template,meta):
    template=template or ''
    values={'anime':meta['anime'],'season':meta['season'],'episode':meta['episode'],'audio':meta['audio'],'qualities':meta['quality']}
    had_placeholders=any('{'+k+'}' in template for k in values)
    for k,v in values.items(): template=template.replace('{'+k+'}',escape(str(v)))
    if not had_placeholders:
        template=template.rstrip()+f"\n\n<b>{escape(meta['anime'])}</b> · S{escape(meta['season'])} EP{escape(meta['episode'])} · {escape(meta['audio'])}"
    return template

async def update_post(db,bot,post,files,finished=False):
    markup=await post_markup(db,bot,post,files,finished)
    try:
        if post.get('has_caption'):
            await bot.edit_message_caption(chat_id=post['channel_id'],message_id=post['message_id'],caption=post['rendered_caption'],reply_markup=markup,parse_mode='HTML')
        else:
            await bot.edit_message_text(chat_id=post['channel_id'],message_id=post['message_id'],text=post['rendered_caption'],reply_markup=markup,parse_mode='HTML')
    except Exception:
        # A caption may be unchanged; Telegram still accepts a markup-only update.
        await bot.edit_message_reply_markup(chat_id=post['channel_id'],message_id=post['message_id'],reply_markup=markup)

@router.callback_query(F.data=='q:save_template')
async def ask_template(cb:CallbackQuery,state:FSMContext):
    await cb.answer(); await state.set_state(TemplateWait.waiting)
    await cb.message.answer('Ab apni existing designed channel post ko yahan forward/copy karke bhejo. Bot uski media + caption/design ko reusable template bana dega.',reply_markup=kb([('Cancel','m:file_store')]))

@router.message(TemplateWait.waiting,F.chat.type=='private')
async def save_template(message:Message,state:FSMContext,db:Database):
    if not (message.text or message.caption or message.photo or message.video or message.document):
        await message.answer('Please ek text/photo/video post forward ya copy karke bhejo.'); return
    data={'chat_id':message.chat.id,'message_id':message.message_id,'caption':message.html_text or '',
          'has_caption':bool(message.caption),'is_text':bool(message.text and not message.caption),
          'saved_by':message.from_user.id}
    await db.set_setting(TEMPLATE_KEY,json.dumps(data,ensure_ascii=False))
    await state.clear()
    await message.answer('✅ Quality Post template save ho gaya. Ab Quality Auto Mode ON karke episode videos bhejo. Har episode ke liye template ki copy se nayi channel post banegi.')

@router.message(Poster.waiting,F.chat.type=='private',F.photo)
async def save_next_poster(message:Message,state:FSMContext,db:Database):
    await db.set_setting(f'fs_next_poster_{message.from_user.id}',message.photo[-1].file_id)
    await state.clear(); await message.answer('✅ Poster saved. It will be used for the next Quality Post only.')

@router.callback_query(F.data=='q:template_preview')
async def template_preview(cb:CallbackQuery,db:Database,bot:Bot):
    raw=await db.get_setting(TEMPLATE_KEY,'')
    if raw:
        try:
            t=json.loads(raw); copied=await bot.copy_message(cb.from_user.id,t['chat_id'],t['message_id'])
            await cb.answer('Saved template preview sent to your private chat')
            return
        except Exception: pass
    sample={'anime':'Sample Anime','season':'1','episode':'12','audio':'SUB','quality':'480p'}
    txt=fill_template(await setting(db,'fs_quality_template'),sample)
    await cb.answer('No forwarded template saved yet',show_alert=True)
    await bot.send_message(cb.from_user.id,'<b>Template Preview</b>\n\n'+txt,parse_mode='HTML')

@router.callback_query(F.data=='q:locked')
async def locked(cb:CallbackQuery): await cb.answer('This quality has not been uploaded yet.',show_alert=True)

@router.callback_query(F.data.startswith('q:preview:'))
async def preview_post(cb:CallbackQuery,db:Database,bot:Bot):
    try: pid=int(cb.data.split(':')[2])
    except: await cb.answer('Invalid post',show_alert=True); return
    post=await db.q_post_by_id(pid)
    if not post: await cb.answer('Post not found',show_alert=True); return
    files=await db.q_files(pid); markup=await post_markup(db,bot,post,files,post['finished'])
    await cb.answer('Quality buttons preview sent')
    await bot.send_message(cb.from_user.id,f"<b>{escape(post['anime'])}</b> · S{post['season']} EP{post['episode']}",reply_markup=markup,parse_mode='HTML')

@router.callback_query(F.data.startswith('q:finish:'))
async def finish_post(cb:CallbackQuery,db:Database,bot:Bot):
    try: pid=int(cb.data.split(':')[2])
    except: await cb.answer('Invalid post',show_alert=True); return
    post=await db.q_post_by_id(pid)
    if not post or post['finished']: await cb.answer('Already finished',show_alert=True); return
    files=await db.q_files(pid); await db.q_finish(pid)
    markup=await post_markup(db,bot,post,files,True)
    try: await bot.edit_message_reply_markup(chat_id=post['channel_id'],message_id=post['message_id'],reply_markup=markup)
    except Exception as e: await cb.answer(f'Could not update post: {str(e)[:120]}',show_alert=True); return
    await cb.answer('Post finished. Unavailable qualities removed.')

@router.message(F.chat.type=='private',F.video | (F.document & F.document.mime_type.startswith('video/')))
async def quality_receiver(message:Message,db:Database,bot:Bot):
    if await setting(db,'fs_auto_mode')!='1': return UNHANDLED
    fname=(message.video.file_name if message.video else message.document.file_name) or ''
    meta=parse_meta(message.caption or fname)
    if not meta: return UNHANDLED
    raw=await db.get_setting(TEMPLATE_KEY,'')
    if not raw:
        await message.answer('⚠️ Pehle File Store panel se “Save Channel Post Template” select karke apni designed channel post forward karo. Video Manager ko video pass kar raha hoon.')
        return UNHANDLED
    target=await db_channel(db); channel=await db.get_default_channel()
    if not target or not channel:
        await message.answer('⚠️ DB Channel aur default publishing channel configure karo. Video Manager ko video pass kar raha hoon.')
        return UNHANDLED
    try:
        template=json.loads(raw)
        stored=await bot.copy_message(target,message.chat.id,message.message_id)
        token=__import__('secrets').token_urlsafe(12)
        file_name=fname or f'{meta["anime"]}_{meta["episode"]}_{meta["quality"]}.mp4'
        file_size=message.video.file_size if message.video else message.document.file_size
        from datetime import datetime,timedelta,timezone
        dm=int(await setting(db,'fs_auto_delete') or 0); ex=int(await setting(db,'fs_link_expiry') or 0); dt=datetime.now(timezone.utc)
        fid=await db.fs_add_file(token=token,db_chat_id=target,db_message_id=stored.message_id,file_name=file_name,file_size=file_size,mime_type='video/mp4',caption=message.html_text if message.caption else '',max_downloads=int(await setting(db,'fs_download_limit') or 0) or None,protect_content=int(await setting(db,'fs_protect') or 0),expires_at=(dt+timedelta(minutes=ex)).strftime('%Y-%m-%d %H:%M:%S') if ex else None,delete_at=(dt+timedelta(minutes=dm)).strftime('%Y-%m-%d %H:%M:%S') if dm else None)
        post=await db.q_get_post(meta['key'])
        if not post:
            post=await db.q_create_post(group_key=meta['key'],channel_id=channel['chat_id'],anime=meta['anime'],season=meta['season'],episode=meta['episode'],audio=meta['audio'])
        if post['finished']:
            await message.answer('⚠️ Ye episode already finish ho chuka hai. File Store mein video save hua, lekin post mein add nahi kiya.')
            return
        if not post.get('message_id'):
            copied=await bot.copy_message(channel['chat_id'],template['chat_id'],template['message_id'])
            base=template.get('caption') or ''
            rendered=fill_template(base or await setting(db,'fs_quality_template'),meta)
            has_caption=bool(template.get('has_caption'))
            if has_caption:
                await bot.edit_message_caption(chat_id=channel['chat_id'],message_id=copied.message_id,caption=rendered,parse_mode='HTML')
            elif template.get('is_text'):
                await bot.edit_message_text(chat_id=channel['chat_id'],message_id=copied.message_id,text=rendered,parse_mode='HTML')
                has_caption=False
            else:
                # A media template without a caption gets the metadata as its caption.
                await bot.edit_message_caption(chat_id=channel['chat_id'],message_id=copied.message_id,caption=rendered,parse_mode='HTML')
                has_caption=True
            await db.q_set_message(post['id'],copied.message_id)
            await db.set_setting(f'fs_qpost_caption_{post["id"]}',rendered)
            await db.set_setting(f'fs_qpost_has_caption_{post["id"]}','1' if has_caption else '0')
            post=await db.q_post_by_id(post['id'])
        await db.q_add_quality(post['id'],meta['quality'],fid)
        # Reuse the legacy channel progress-card renderer so the progress appears below the copied template post.
        abort=asyncio.Event()
        progress_finished, progress_message_id = await ProgressService().run_channel(
            bot, post['channel_id'], file_name, file_size, 1.0, abort, done0=0, files=1
        )
        # Option 2: remove only the temporary progress card after successful completion.
        # Keep the episode post and its quality/File Store buttons untouched.
        if progress_finished and progress_message_id:
            try:
                await bot.delete_message(
                    chat_id=post['channel_id'],
                    message_id=progress_message_id,
                )
            except Exception:
                # Telegram may reject deletion if the message was already removed or
                # the bot lacks delete permissions; publishing can still complete.
                pass
        files=await db.q_files(post['id']); markup=await post_markup(db,bot,post,files)
        await bot.edit_message_reply_markup(chat_id=post['channel_id'],message_id=post['message_id'],reply_markup=markup)
        await message.answer(f'✅ {meta["quality"]} processed. Template copy published for {meta["anime"]} · S{meta["season"]} EP{meta["episode"]}.')
    except Exception as e:
        await message.answer(f'❌ Quality Post failed: {escape(str(e)[:250])}')
