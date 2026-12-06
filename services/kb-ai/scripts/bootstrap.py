"""Arranque idempotente de kb-ai: si la base está vacía, importa los 9 artículos
G-04 como BORRADORES. Ninguno se autoriza solo: lo decide un supervisor."""
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.kb import KbDocument


def main() -> None:
    if not settings.kb_auto_import:
        print("kb-ai: importación automática desactivada")
        return
    with SessionLocal() as db:
        count = db.scalar(select(func.count(KbDocument.id))) or 0
    if count:
        print(f"kb-ai: la base ya tiene {count} documentos; no se importa nada")
        return
    from scripts.import_kb_drafts import import_all
    import_all()


if __name__ == "__main__":
    main()
