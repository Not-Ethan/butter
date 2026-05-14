from butter.models.document import Document, DocumentKind


async def test_document_can_be_persisted(db_session):
    doc = Document(
        deal_id="deal_1",
        owner_user_id="user_1",
        kind=DocumentKind.UNKNOWN,
        storage_key="docs/deal_1/abc.pdf",
        original_filename="abc.pdf",
        content_type="application/pdf",
        size_bytes=1234,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)
    assert doc.id is not None
    assert doc.kind == DocumentKind.UNKNOWN
