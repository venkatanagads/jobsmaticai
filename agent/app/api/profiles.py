"""
Profiles API — upload, list, update, delete resume profiles.
PDFs are parsed locally via PyMuPDF and stored as text in SQLite.
The original PDF path is saved so the user can re-parse if needed.
"""
import uuid
import json
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException
from pydantic import BaseModel
import fitz  # PyMuPDF

from app.db.database import get_db
from app.config import settings

router = APIRouter()


class ProfileUpdate(BaseModel):
    role_name: str
    role_tags: list[str] = []
    is_active: bool = True


@router.get("/")
async def list_profiles():
    async with await get_db() as db:
        async with db.execute("SELECT * FROM profiles ORDER BY created_at DESC") as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.post("/")
async def upload_profile(
    role_name: str,
    role_tags: str = "",
    file: UploadFile = File(...),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted")

    # Read and parse PDF locally — file never leaves the machine
    contents = await file.read()

    try:
        doc = fitz.open(stream=contents, filetype="pdf")
        parsed_text = "\n".join(page.get_text() for page in doc).strip()
    except Exception as e:
        raise HTTPException(422, f"Could not parse PDF: {e}")

    if len(parsed_text) < 100:
        raise HTTPException(422, "PDF appears to be empty or image-only — please use a text-based PDF")

    # Save the PDF to the local profiles directory
    safe_name = file.filename.replace(" ", "_")
    dest = settings.PROFILES_DIR / safe_name
    dest.write_bytes(contents)

    tags = [t.strip() for t in role_tags.split(",") if t.strip()] if role_tags else []

    profile_id = str(uuid.uuid4())
    async with await get_db() as db:
        await db.execute(
            """INSERT INTO profiles(id, role_name, role_tags, file_path, parsed_text)
               VALUES (?, ?, ?, ?, ?)""",
            (profile_id, role_name, json.dumps(tags), str(dest), parsed_text),
        )
        await db.commit()

    return {
        "id": profile_id,
        "role_name": role_name,
        "role_tags": tags,
        "file_path": str(dest),
        "parsed_chars": len(parsed_text),
        "message": "Profile uploaded and parsed successfully",
    }


@router.put("/{profile_id}")
async def update_profile(profile_id: str, body: ProfileUpdate):
    async with await get_db() as db:
        await db.execute(
            """UPDATE profiles SET role_name=?, role_tags=?, is_active=?,
               updated_at=datetime('now') WHERE id=?""",
            (body.role_name, json.dumps(body.role_tags), int(body.is_active), profile_id),
        )
        await db.commit()
    return {"message": "Profile updated"}


@router.delete("/{profile_id}")
async def delete_profile(profile_id: str):
    async with await get_db() as db:
        async with db.execute("SELECT file_path FROM profiles WHERE id=?", (profile_id,)) as cur:
            row = await cur.fetchone()
        if row and row["file_path"]:
            try:
                Path(row["file_path"]).unlink(missing_ok=True)
            except Exception:
                pass
        await db.execute("DELETE FROM profiles WHERE id=?", (profile_id,))
        await db.commit()
    return {"message": "Profile deleted"}
