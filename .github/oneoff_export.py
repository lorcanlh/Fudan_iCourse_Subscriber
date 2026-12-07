"""Export only the four authorized courses in an encrypted envelope.

The archive contains only each lecture's original transcript and AI summary,
plus minimal course/lecture metadata. Plaintext is kept in memory on the runner;
the only artifact written to disk is the encrypted envelope.
"""
import base64
import io
import json
import os
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.Hash import SHA256
from Crypto.PublicKey import RSA

COURSE_TITLE_KEYWORDS = (
    "属性数据分析",
    "统计计算",
    "高等概率论",
    "强化学习",
)


def export(db_path, public_path, output_path):
    db_uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(db_uri, uri=True) as db:
        db.row_factory = sqlite3.Row

        all_courses = [
            dict(row)
            for row in db.execute(
                "SELECT course_id, title, teacher FROM courses ORDER BY title, course_id"
            )
        ]
        selected_courses = [
            course for course in all_courses
            if any(keyword in (course.get("title") or "") for keyword in COURSE_TITLE_KEYWORDS)
        ]
        if not selected_courses:
            raise RuntimeError("None of the four target courses matched the database.")

        course_ids = [course["course_id"] for course in selected_courses]
        placeholders = ",".join("?" for _ in course_ids)
        lectures = [
            dict(row)
            for row in db.execute(
                f"""
                SELECT
                    l.sub_id, l.course_id, l.sub_title, l.date,
                    l.transcript, l.summary, l.summary_model, l.processed_at,
                    c.title AS course_title, c.teacher
                FROM lectures AS l
                JOIN courses AS c ON c.course_id = l.course_id
                WHERE l.course_id IN ({placeholders})
                ORDER BY c.title, l.date, l.sub_id
                """,
                course_ids,
            )
        ]

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "course_title_keywords": list(COURSE_TITLE_KEYWORDS),
        "course_count": len(selected_courses),
        "lecture_count": len(lectures),
        "transcript_count": sum(bool(row.get("transcript")) for row in lectures),
        "summary_count": sum(bool(row.get("summary")) for row in lectures),
    }

    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "courses.json",
            json.dumps(selected_courses, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "lectures.json",
            json.dumps(lectures, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2),
        )

    # Hybrid encryption: AES-256-GCM for the archive, RSA-OAEP-SHA256
    # for the one-time AES key. The matching private key stays outside GitHub.
    aes_key = os.urandom(32)
    aes = AES.new(aes_key, AES.MODE_GCM)
    ciphertext, tag = aes.encrypt_and_digest(archive_buffer.getvalue())
    rsa = RSA.import_key(Path(public_path).read_bytes())
    wrapped_key = PKCS1_OAEP.new(rsa, hashAlgo=SHA256).encrypt(aes_key)

    envelope = {
        "version": 1,
        "algorithm": "RSA-OAEP-SHA256+AES-256-GCM",
        "key": base64.b64encode(wrapped_key).decode("ascii"),
        "nonce": base64.b64encode(aes.nonce).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }
    Path(output_path).write_text(
        json.dumps(envelope, separators=(",", ":")),
        encoding="utf-8",
    )

    print(
        "Encrypted export prepared: "
        f"{manifest['course_count']} courses, "
        f"{manifest['lecture_count']} lectures, "
        f"{manifest['transcript_count']} transcripts, "
        f"{manifest['summary_count']} summaries."
    )
    print("No plaintext course text was written to the artifact or repository.")


if __name__ == "__main__":
    export("data/icourse.db", ".github/oneoff-public.pem", "course-text.enc")
