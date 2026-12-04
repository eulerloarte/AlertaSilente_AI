"""Reconocimiento opcional de hablantes inscritos en una sala. Audio únicamente en memoria."""
import base64
import json
import threading
import numpy as np
from .config import MODELS_DIR

class SocialVoice:
    def __init__(self, services):
        self.sv=services
        self.lock=threading.Lock()
        self.encoder=None
        db=services.db
        with db._lock, db._conn as c:
            c.executescript("""CREATE TABLE IF NOT EXISTS room_voice(room TEXT,user TEXT,embedding TEXT,PRIMARY KEY(room,user));
                CREATE TRIGGER IF NOT EXISTS clean_voice_user AFTER DELETE ON users BEGIN
                DELETE FROM room_voice WHERE user=OLD.username OR room NOT IN (SELECT id FROM circle); END;""")

    def process(self,user,data):
        db=self.sv.db
        room=str(data.get("room",""))
        with db._lock,db._conn as c:
            if not c.execute("SELECT 1 FROM circle_member WHERE room=? AND user=?",(room,user)).fetchone():
                raise ValueError("Se requiere pertenecer a la sala.")
            op=data.get("op")
            if op=="forget":
                c.execute("DELETE FROM room_voice WHERE room=? AND user=?",(room,user))
                return {"ok":True}
        if op not in ("enroll","phrase"):raise ValueError("Acción desconocida.")
        if op=="enroll" and data.get("consent") is not True:raise ValueError("Se requiere consentimiento.")
        raw=base64.b64decode(data.get("pcm",""),validate=True)
        if not 16000<=len(raw)<=180000 or len(raw)%2:raise ValueError("Habla durante al menos un segundo.")
        samples=np.frombuffer(raw,dtype="<i2").astype(np.float32)/32768
        if np.sqrt(np.mean(samples**2))<.003:raise ValueError("Volumen insuficiente.")
        with self.lock:
            if self.encoder is None:
                import sherpa_onnx
                cfg=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(MODELS_DIR/"campplus.onnx"),num_threads=2)
                self.encoder=sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
            stream=self.encoder.create_stream()
            stream.accept_waveform(sample_rate=16000,waveform=samples)
            stream.input_finished()
            if not self.encoder.is_ready(stream):raise ValueError("Muestra insuficiente.")
            v=np.array(self.encoder.compute(stream))
            norm=np.linalg.norm(v)
            if not np.isfinite(norm) or norm<1e-8:raise ValueError("No se pudo analizar la muestra.")
            v=v/norm
            text=self.sv.get_transcriber().transcribe(samples) if op=="phrase" else ""
        with db._lock,db._conn as c:
            if not c.execute("SELECT 1 FROM circle_member WHERE room=? AND user=?",(room,user)).fetchone():
                raise ValueError("La sesión de sala terminó.")
            if op=="enroll":
                c.execute("INSERT OR REPLACE INTO room_voice VALUES(?,?,?)",(room,user,json.dumps(v.tolist())))
                return {"ok":True}
            ranked=sorted(((float(np.dot(v,json.loads(r[1]))),r[0]) for r in c.execute("SELECT user,embedding FROM room_voice WHERE room=?",(room,))),reverse=True)
            label="Voz sin identificar"
            if ranked and ranked[0][0]>=.65 and (len(ranked)==1 or ranked[0][0]-ranked[1][0]>=.12):
                label="Posible voz de "+ranked[0][1]
            if text.strip():
                import time
                c.execute("INSERT INTO circle_msg(room,author,kind,body,ts) VALUES(?,?,?,?,?)",(room,user,"micrófono compartido",label+" · "+text[:1100],time.time()))
            return {"label":label,"text":text}
