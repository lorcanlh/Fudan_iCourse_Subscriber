import base64, io, json, os, sqlite3, zipfile
from pathlib import Path
from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.Hash import SHA256
from Crypto.PublicKey import RSA

with sqlite3.connect(Path('data/icourse.db').resolve().as_uri()+'?mode=ro',uri=True) as db:
    db.row_factory=sqlite3.Row
    rows=[dict(r) for r in db.execute("""SELECT l.sub_id,l.course_id,l.sub_title,l.date,l.transcript,l.summary,l.summary_model,l.error_stage,c.title AS course_title,c.teacher
        FROM lectures l LEFT JOIN courses c USING(course_id)
        WHERE l.course_id IN ('37581','39303','40183','40356') ORDER BY l.date,l.course_id,l.sub_id""")]
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
    z.writestr('lectures.json',json.dumps(rows,ensure_ascii=False))
key=os.urandom(32)
a=AES.new(key,AES.MODE_GCM)
ct,tag=a.encrypt_and_digest(buf.getvalue())
wrapped=PKCS1_OAEP.new(RSA.import_key(Path('.github/transfer-public.pem').read_bytes()),hashAlgo=SHA256).encrypt(key)
envelope={k:base64.b64encode(v).decode() for k,v in {'key':wrapped,'nonce':a.nonce,'tag':tag,'ciphertext':ct}.items()}
Path('course-text.enc').write_text(json.dumps(envelope))
print('Encrypted export prepared.')
