"""Entrega por dispositivo, recuperación por cursor y Web Push opcional."""
import base64
import json
import secrets
import threading
import time
from urllib.parse import urlparse

SCHEMA = """
CREATE TABLE IF NOT EXISTS linked_device(id TEXT, user TEXT, name TEXT, receives INTEGER, seen REAL, subscription TEXT, PRIMARY KEY(id,user));
CREATE TABLE IF NOT EXISTS delivery(id INTEGER PRIMARY KEY, event TEXT UNIQUE, owner TEXT, ts REAL, payload TEXT);
CREATE TABLE IF NOT EXISTS receipt(event TEXT, user TEXT, device TEXT, seen REAL, PRIMARY KEY(event,user));
CREATE INDEX IF NOT EXISTS delivery_owner ON delivery(owner,id);
CREATE TRIGGER IF NOT EXISTS clean_device_user AFTER DELETE ON users BEGIN
 DELETE FROM linked_device WHERE user=OLD.username;
 DELETE FROM delivery WHERE owner=OLD.username;
 DELETE FROM receipt WHERE user=OLD.username;
END;
"""

class DeviceSync:
    def __init__(self, db):
        self.db = db
        with db._lock, db._conn:
            db._conn.executescript(SCHEMA)

    def store(self, payload, owner="", event=None, mobile=None):
        event = event or secrets.token_hex(16)
        stamp = payload.get("timestamp",time.time()*1000)
        if not isinstance(stamp,(int,float)) or not 0 < stamp <= (time.time()+300)*1000: stamp=time.time()*1000
        with self.db._lock, self.db._conn as c:
            cur = c.execute("INSERT OR IGNORE INTO delivery(event,owner,ts,payload) VALUES(?,?,?,?)",
                            (event,owner,stamp/1000,json.dumps(payload,ensure_ascii=False)))
            fresh = cur.rowcount == 1
            if fresh and mobile:
                a, latency = mobile
                c.execute("INSERT INTO events(ts,key,title,priority,confidence,source,latency_ms,repeats) VALUES(?,?,?,?,?,?,?,?)",
                          (stamp/1000,a.key,a.title,int(a.priority),a.confidence,"mobile",latency,a.repeats))
            c.execute("DELETE FROM delivery WHERE ts<?",(time.time()-30*86400,))
            c.execute("DELETE FROM receipt WHERE event NOT IN (SELECT event FROM delivery)")
        return event, fresh

    def poll(self,user,data):
        device=str(data.get("device",""))[:80]
        if not device: raise ValueError("Falta el dispositivo.")
        with self.db._lock, self.db._conn as c:
            c.execute("""INSERT INTO linked_device(id,user,name,receives,seen) VALUES(?,?,?,?,?)
                        ON CONFLICT(id,user) DO UPDATE SET seen=excluded.seen""",(device,user,"Mi teléfono",1,time.time()))
            op=data.get("op","poll")
            if op=="configure":
                c.execute("UPDATE linked_device SET name=?,receives=? WHERE id=? AND user=?",(str(data.get("name","Teléfono"))[:60],int(bool(data.get("receive"))),device,user))
            if op=="mutePush":
                c.execute("UPDATE linked_device SET subscription=NULL WHERE id=? AND user=?",(device,user))
            if op=="unlink":
                c.execute("DELETE FROM linked_device WHERE id=? AND user=?",(device,user))
                return {"ok":True}
            if op=="viewed":
                evt=data.get("event")
                c.execute("""INSERT OR REPLACE INTO receipt SELECT event,?,?,? FROM delivery WHERE event=? AND owner IN ('',?)""",(user,device,time.time(),evt,user))
            if op=="subscribe":
                sub=data.get("subscription",{})
                host=urlparse(sub.get("endpoint","")).hostname or ""
                if urlparse(sub.get("endpoint","")).scheme!="https" or not (host=="fcm.googleapis.com" or host.endswith(".push.services.mozilla.com") or host.endswith(".notify.windows.com") or host.endswith(".push.apple.com")):
                    raise ValueError("Proveedor de notificaciones no compatible.")
                c.execute("UPDATE linked_device SET subscription=NULL WHERE id=? AND user<>?",(device,user))
                c.execute("UPDATE linked_device SET subscription=? WHERE id=? AND user=?",(json.dumps(sub),device,user))
            linked=[dict(r) for r in c.execute("SELECT id,name,receives,seen FROM linked_device WHERE user=?",(user,))]
            newest=c.execute("SELECT COALESCE(MAX(id),0) FROM delivery WHERE owner IN ('',?)",(user,)).fetchone()[0]
            cursor=max(0,int(data.get("cursor",newest)))
            records=[dict(r) for r in c.execute("SELECT id,event,ts,payload FROM delivery WHERE owner IN ('',?) AND id>? ORDER BY id LIMIT 100",(user,cursor))]
            viewed=[dict(r) for r in c.execute("SELECT event,seen FROM receipt WHERE user=? ORDER BY seen DESC LIMIT 100",(user,))]
        return {"devices":linked,"records":[{**r,"payload":json.loads(r["payload"])} for r in records],"cursor":records[-1]["id"] if records else max(cursor,newest),"viewed":viewed}

    def push_key(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        with self.db._lock, self.db._conn as c:
            row=c.execute("SELECT value FROM preferences WHERE key='push.vapid'").fetchone()
            if row: pem=row[0]
            else:
                pem=ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode()
                c.execute("INSERT INTO preferences VALUES('push.vapid',?)",(pem,))
        key=serialization.load_pem_private_key(pem.encode(),password=None)
        raw=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode(),pem

    def push(self, payload, owner=""):
        with self.db._lock:
            rows=list(self.db._conn.execute("SELECT id,user,subscription FROM linked_device JOIN users ON username=user WHERE active=1 AND receives=1 AND subscription IS NOT NULL AND (?='' OR user=?)",(owner,owner)))
        if not rows:return
        def send():
            from pywebpush import webpush,WebPushException
            from py_vapid import Vapid02
            import logging
            _,pem=self.push_key()
            signer=Vapid02.from_pem(pem.encode())
            for dev,user,sub in rows:
                try:
                    webpush(subscription_info=json.loads(sub),data=json.dumps(payload),vapid_private_key=signer,
                            vapid_claims={"sub":"mailto:admin@alertasilente.example"},ttl=45,timeout=8)
                except WebPushException as exc:
                    if exc.response is not None and exc.response.status_code in (404,410):
                        with self.db._lock,self.db._conn as c:
                            c.execute("UPDATE linked_device SET subscription=NULL WHERE id=? AND user=?",(dev,user))
                    else:logging.getLogger(__name__).warning("No se pudo entregar un aviso push.")
        threading.Thread(target=send,daemon=True).start()
