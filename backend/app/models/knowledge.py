"""Knowledge base for the chatbot: university documents (rules, FAQs, handbooks) split into chunks.

Chunks have a MySQL FULLTEXT index for keyword search. When vector search is on, each chunk is
also embedded in ChromaDB under the id `chunk-<id>` (see app/ai/chatbot/retrieval.py).
"""
from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BigId, Base, IdMixin, TimestampMixin, table_args

LongText = Text().with_variant(mysql.MEDIUMTEXT(), "mysql")


class KnowledgeDoc(IdMixin, TimestampMixin, Base):
    __tablename__ = "kb_documents"

    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40), default="general", index=True)
    body: Mapped[str] = mapped_column(LongText)
    source_name: Mapped[str | None] = mapped_column(String(255))  # uploaded file name, if any
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)

    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True,
        order_by="KnowledgeChunk.position")


class KnowledgeChunk(IdMixin, Base):
    __tablename__ = "kb_chunks"
    __table_args__ = table_args(Index("ft_kb_chunks_text", "heading", "content", mysql_prefix="FULLTEXT"))

    document_id: Mapped[int] = mapped_column(BigId, ForeignKey("kb_documents.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)

    document: Mapped[KnowledgeDoc] = relationship(back_populates="chunks")
