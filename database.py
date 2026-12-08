"""Async SQLite persistence for the video manager and File Store modules."""
import os, shutil
import aiosqlite
from models import SCHEMA, DEFAULT_SETTINGS

EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_users(user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, banned INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS fs_files(id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE NOT NULL, db_chat_id INTEGER NOT NULL, db_message_id INTEGER NOT NULL, file_name TEXT, file_size INTEGER, mime_type TEXT, caption TEXT, downloads INTEGER NOT NULL DEFAULT 0, max_downloads INTEGER, protect_content INTEGER NOT NULL DEFAULT 0, expires_at TEXT, delete_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS fs_sub_channels(chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL, join_url TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS fs_download_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, file_id INTEGER, user_id INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_fs_delete_at ON fs_files(delete_at);
CREATE INDEX IF NOT EXISTS idx_fs_expiry ON fs_files(expires_at);
CREATE TABLE IF NOT EXISTS quality_posts(id INTEGER PRIMARY KEY AUTOINCREMENT, group_key TEXT UNIQUE NOT NULL, channel_id INTEGER NOT NULL, message_id INTEGER, anime TEXT, season TEXT, episode TEXT, audio TEXT, poster_file_id TEXT, finished INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS quality_files(id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER NOT NULL REFERENCES quality_posts(id) ON DELETE CASCADE, quality TEXT NOT NULL, fs_file_id INTEGER NOT NULL REFERENCES fs_files(id) ON DELETE CASCADE, UNIQUE(post_id,quality));
"""

class Database:
    def __init__(self, path): self.path=path; self.conn=None
    async def connect(self):
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        self.conn=await aiosqlite.connect(self.path); self.conn.row_factory=aiosqlite.Row
        await self.conn.execute('PRAGMA foreign_keys=ON'); await self.conn.executescript(SCHEMA); await self.conn.executescript(EXTRA_SCHEMA)
        cols={r[1] for r in await (await self.conn.execute('PRAGMA table_info(fs_files)')).fetchall()}
        if 'max_downloads' not in cols: await self.conn.execute('ALTER TABLE fs_files ADD COLUMN max_downloads INTEGER')
        if 'protect_content' not in cols: await self.conn.execute('ALTER TABLE fs_files ADD COLUMN protect_content INTEGER NOT NULL DEFAULT 0')
        for k,v in DEFAULT_SETTINGS.items(): await self.conn.execute('INSERT OR IGNORE INTO bot_settings(key,value) VALUES(?,?)',(k,v))
        await self.conn.commit()
    async def close(self):
        if self.conn: await self.conn.close(); self.conn=None
    async def _one(self, sql, args=()):
        cur=await self.conn.execute(sql,args); r=await cur.fetchone(); await cur.close(); return dict(r) if r else None
    async def _all(self, sql, args=()):
        cur=await self.conn.execute(sql,args); rows=await cur.fetchall(); await cur.close(); return [dict(x) for x in rows]
    async def _run(self, sql,args=()):
        cur=await self.conn.execute(sql,args); await self.conn.commit(); return cur
    async def ensure_owner(self, uid): await self._run("INSERT INTO admins(user_id,role) VALUES(?,'owner') ON CONFLICT(user_id) DO UPDATE SET role='owner'",(uid,))
    async def get_role(self,uid):
        r=await self._one('SELECT role FROM admins WHERE user_id=?',(uid,)); return r['role'] if r else None
    async def add_admin(self,uid,role,by): await self._run('INSERT INTO admins(user_id,role,added_by) VALUES(?,?,?)',(uid,role,by))
    async def list_admins(self): return await self._all('SELECT * FROM admins ORDER BY CASE role WHEN \'owner\' THEN 0 WHEN \'admin\' THEN 1 ELSE 2 END,user_id')
    async def remove_admin(self,uid): await self._run("DELETE FROM admins WHERE user_id=? AND role!='owner'",(uid,))
    async def set_admin_role(self,uid,role): await self._run("UPDATE admins SET role=? WHERE user_id=? AND role!='owner'",(role,uid))
    async def add_channel(self,chat_id,name,username,by):
        c=await self._run('INSERT INTO channels(chat_id,name,username,added_by) VALUES(?,?,?,?)',(chat_id,name,username,by)); return c.lastrowid
    async def list_channels(self): return await self._all('SELECT * FROM channels ORDER BY is_default DESC,name')
    async def get_channel(self,cid): return await self._one('SELECT * FROM channels WHERE id=?',(cid,))
    async def get_channel_by_chat(self,chat): return await self._one('SELECT * FROM channels WHERE chat_id=?',(chat,))
    async def get_default_channel(self): return await self._one('SELECT * FROM channels WHERE is_default=1 LIMIT 1')
    async def set_default_channel(self,cid):
        await self.conn.execute('UPDATE channels SET is_default=0'); await self.conn.execute('UPDATE channels SET is_default=1 WHERE id=?',(cid,)); await self.conn.commit()
    async def rename_channel(self,cid,name): await self._run('UPDATE channels SET name=? WHERE id=?',(name,cid))
    async def delete_channel(self,cid): await self._run('DELETE FROM channels WHERE id=?',(cid,))
    async def channel_pub_count(self,cid):
        r=await self._one('SELECT COUNT(*) n FROM publications WHERE channel_id=?',(cid,)); return r['n']
    async def add_video(self,**kw):
        keys=['uploader_id','src_chat_id','src_message_id','kind','file_id','file_unique_id','file_name','file_size','duration','caption','original_caption']
        cur=await self._run(f"INSERT INTO videos({','.join(keys)}) VALUES({','.join('?' for _ in keys)})",tuple(kw.get(k) for k in keys)); return cur.lastrowid
    async def get_video(self,vid): return await self._one('SELECT * FROM videos WHERE id=?',(vid,))
    async def set_caption(self,vid,caption): await self._run('UPDATE videos SET caption=? WHERE id=?',(caption,vid))
    async def set_targets(self,vid,ids): await self._run('UPDATE videos SET targets=? WHERE id=?',(','.join(map(str,ids)),vid))
    async def set_video_status(self,vid,status): await self._run('UPDATE videos SET status=? WHERE id=?',(status,vid))
    async def delete_video(self,vid): await self._run('DELETE FROM videos WHERE id=?',(vid,))
    async def list_pending(self,limit=20): return await self._all("SELECT * FROM videos WHERE status='pending' ORDER BY id DESC LIMIT ?",(limit,))
    async def list_managed(self,offset=0,limit=20): return await self._all("SELECT * FROM videos WHERE status='managed' ORDER BY id DESC LIMIT ? OFFSET ?",(limit,offset))
    async def count_managed(self):
        r=await self._one("SELECT COUNT(*) n FROM videos WHERE status='managed'"); return r['n']
    async def search_managed(self,q): return await self._all("SELECT * FROM videos WHERE status='managed' AND (caption LIKE ? OR file_name LIKE ?) ORDER BY id DESC LIMIT 30",(f'%{q}%',f'%{q}%'))
    async def add_pub(self,vid,cid,mid,status,error,by):
        c=await self._run('INSERT INTO publications(video_id,channel_id,dest_message_id,status,error,published_by) VALUES(?,?,?,?,?,?)',(vid,cid,mid,status,error,by)); return c.lastrowid
    async def update_pub(self,pid,status,mid,error,by): await self._run('UPDATE publications SET status=?,dest_message_id=?,error=?,published_by=?,created_at=CURRENT_TIMESTAMP WHERE id=?',(status,mid,error,by,pid))
    async def get_pub(self,pid): return await self._one('SELECT p.*,c.name channel_name,c.chat_id FROM publications p LEFT JOIN channels c ON c.id=p.channel_id WHERE p.id=?',(pid,))
    async def list_pubs(self,vid): return await self._all('SELECT p.*,c.name channel_name,c.chat_id FROM publications p LEFT JOIN channels c ON c.id=p.channel_id WHERE p.video_id=? ORDER BY p.id DESC',(vid,))
    async def has_success(self,vid,cid): return bool(await self._one("SELECT 1 ok FROM publications WHERE video_id=? AND channel_id=? AND status='success' LIMIT 1",(vid,cid)))
    async def mark_pub_deleted(self,pid): await self._run("UPDATE publications SET status='deleted' WHERE id=?",(pid,))
    async def add_template(self,name,text,by): await self._run('INSERT INTO caption_templates(name,text,created_by) VALUES(?,?,?)',(name,text,by))
    async def list_templates(self): return await self._all('SELECT * FROM caption_templates ORDER BY name')
    async def get_template(self,tid): return await self._one('SELECT * FROM caption_templates WHERE id=?',(tid,))
    async def get_default_template(self): return await self._one('SELECT * FROM caption_templates WHERE is_default=1 LIMIT 1')
    async def set_default_template(self,tid):
        await self.conn.execute('UPDATE caption_templates SET is_default=0'); await self.conn.execute('UPDATE caption_templates SET is_default=1 WHERE id=?',(tid,)); await self.conn.commit()
    async def delete_template(self,tid): await self._run('DELETE FROM caption_templates WHERE id=?',(tid,))
    async def add_scheduled(self,vid,cid,run_at,by,force=False): await self._run('INSERT INTO scheduled_posts(video_id,channel_id,run_at,created_by,force) VALUES(?,?,?,?,?)',(vid,cid,run_at,by,int(force)))
    async def list_sched(self,vid=None):
        sql="SELECT s.*,c.name channel_name FROM scheduled_posts s LEFT JOIN channels c ON c.id=s.channel_id WHERE s.status='pending'"; args=()
        if vid is not None: sql+=' AND s.video_id=?'; args=(vid,)
        return await self._all(sql+' ORDER BY s.run_at',args)
    async def due_sched(self,now): return await self._all("SELECT * FROM scheduled_posts WHERE status='pending' AND run_at<=? ORDER BY run_at",(now,))
    async def has_pending_sched(self,vid,cid): return bool(await self._one("SELECT 1 FROM scheduled_posts WHERE video_id=? AND channel_id=? AND status='pending'",(vid,cid)))
    async def cancel_sched(self,sid):
        c=await self._run("UPDATE scheduled_posts SET status='cancelled' WHERE id=? AND status='pending'",(sid,)); return c.rowcount>0
    async def set_sched_status(self,sid,status,error=None): await self._run('UPDATE scheduled_posts SET status=?,error=? WHERE id=?',(status,error,sid))
    async def get_setting(self,key,default=None):
        r=await self._one('SELECT value FROM bot_settings WHERE key=?',(key,)); return r['value'] if r else default
    async def set_setting(self,key,value): await self._run('INSERT INTO bot_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(value)))
    async def log(self,uid,action,details=''): await self._run('INSERT INTO activity_logs(user_id,action,details) VALUES(?,?,?)',(uid,action,details))
    async def recent_logs(self,limit=20): return await self._all('SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?',(limit,))
    async def bump_received(self):
        n=int(await self.get_setting('received_total','0') or 0)+1; await self.set_setting('received_total',str(n))
    async def stats(self):
        def c(sql): return sql
        vals={}
        for k,sql in {'channels':'SELECT COUNT(*) n FROM channels','received':'SELECT COUNT(*) n FROM videos','managed':"SELECT COUNT(*) n FROM videos WHERE status='managed'",'pending':"SELECT COUNT(*) n FROM videos WHERE status='pending'",'ok':"SELECT COUNT(*) n FROM publications WHERE status='success'",'failed':"SELECT COUNT(*) n FROM publications WHERE status='failed'",'scheduled':"SELECT COUNT(*) n FROM scheduled_posts WHERE status='pending'"}.items(): vals[k]=(await self._one(sql))['n']
        return vals
    async def backup_to(self,path):
        await self.conn.commit(); dest=aiosqlite.connect(path)
        async with dest: await self.conn.backup(dest)
    async def replace_with(self,path):
        await self.close(); shutil.copy2(path,self.path); await self.connect()
    async def q_get_post(self,key): return await self._one('SELECT * FROM quality_posts WHERE group_key=?',(key,))
    async def q_create_post(self,**kw):
        cur=await self._run('INSERT OR IGNORE INTO quality_posts(group_key,channel_id,anime,season,episode,audio,poster_file_id) VALUES(?,?,?,?,?,?,?)',(kw['group_key'],kw['channel_id'],kw['anime'],kw['season'],kw['episode'],kw.get('audio'),kw.get('poster_file_id')))
        return await self.q_get_post(kw['group_key'])
    async def q_set_message(self,pid,mid): await self._run('UPDATE quality_posts SET message_id=? WHERE id=?',(mid,pid))
    async def q_add_quality(self,pid,quality,fid): await self._run('INSERT OR REPLACE INTO quality_files(post_id,quality,fs_file_id) VALUES(?,?,?)',(pid,quality,fid))
    async def q_files(self,pid): return await self._all('SELECT q.*,f.token,f.db_chat_id,f.db_message_id FROM quality_files q JOIN fs_files f ON f.id=q.fs_file_id WHERE q.post_id=?',(pid,))
    async def q_finish(self,pid): await self._run('UPDATE quality_posts SET finished=1 WHERE id=?',(pid,))
    async def q_post_by_id(self,pid): return await self._one('SELECT * FROM quality_posts WHERE id=?',(pid,))
    # File Store persistence
    async def fs_register_user(self,user): await self._run('INSERT INTO fs_users(user_id,username,first_name) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET username=excluded.username,first_name=excluded.first_name',(user.id,user.username,user.first_name))
    async def fs_user(self,uid): return await self._one('SELECT * FROM fs_users WHERE user_id=?',(uid,))
    async def fs_ban(self,uid,banned): await self._run('INSERT INTO fs_users(user_id,banned) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET banned=excluded.banned',(uid,int(banned)))
    async def fs_users(self): return await self._all('SELECT * FROM fs_users ORDER BY created_at DESC')
    async def fs_add_file(self,**kw):
        keys=['token','db_chat_id','db_message_id','file_name','file_size','mime_type','caption','max_downloads','protect_content','expires_at','delete_at']; cur=await self._run(f"INSERT INTO fs_files({','.join(keys)}) VALUES({','.join('?' for _ in keys)})",tuple(kw.get(k) for k in keys)); return cur.lastrowid
    async def fs_file(self,token): return await self._one('SELECT * FROM fs_files WHERE token=?',(token,))
    async def fs_delete_file(self,fid): await self._run('DELETE FROM fs_files WHERE id=?',(fid,))
    async def fs_expired_files(self,now): return await self._all('SELECT * FROM fs_files WHERE delete_at IS NOT NULL AND delete_at<=?',(now,))
    async def fs_inc_download(self,fid,uid):
        await self._run('UPDATE fs_files SET downloads=downloads+1 WHERE id=?',(fid,)); await self._run('INSERT INTO fs_download_logs(file_id,user_id) VALUES(?,?)',(fid,uid))
    async def fs_add_sub_channel(self,chat_id,title,url): await self._run('INSERT OR REPLACE INTO fs_sub_channels(chat_id,title,join_url,enabled) VALUES(?,?,?,1)',(chat_id,title,url))
    async def fs_sub_channels(self): return await self._all('SELECT * FROM fs_sub_channels WHERE enabled=1 ORDER BY title')
    async def fs_remove_sub_channel(self,chat_id): await self._run('DELETE FROM fs_sub_channels WHERE chat_id=?',(chat_id,))
    async def fs_stats(self):
        return {'users':(await self._one('SELECT COUNT(*) n FROM fs_users'))['n'],'files':(await self._one('SELECT COUNT(*) n FROM fs_files'))['n'],'downloads':(await self._one('SELECT COALESCE(SUM(downloads),0) n FROM fs_files'))['n'],'top':await self._all('SELECT * FROM fs_files ORDER BY downloads DESC LIMIT 5')}
