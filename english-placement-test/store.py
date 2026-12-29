"""Guarda os testes em andamento em um arquivo SQLite.

Assim eles sobrevivem a uma reinicialização do servidor, e o site pode rodar com
mais de um processo. A pasta do arquivo vem da variável de ambiente DATA_DIR.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from engine import Question, TestSession

DATA_DIR = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parent / "data")
KEEP_FOR = 24 * 60 * 60  # segundos sem atividade até apagar um teste
MAX_SESSIONS = 50_000    # limite para ninguém encher o disco; os mais antigos saem


class SessionNotFound(Exception):
    """A sessão não existe ou expirou."""


class Store:
    def __init__(self, bank: list[Question], folder: Path = DATA_DIR) -> None:
        self.bank = bank
        folder.mkdir(parents=True, exist_ok=True)
        self.file = folder / "testes.db"
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions "
                       "(id TEXT PRIMARY KEY, last_seen REAL NOT NULL, data TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS by_last_seen ON sessions (last_seen)")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.file, timeout=10, isolation_level=None)
        try:
            # Trava a escrita desde a leitura: dois pedidos não se atropelam.
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    @staticmethod
    def _write(db: sqlite3.Connection, session: TestSession) -> None:
        db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?, ?)",
                   (session.id, time.time(), json.dumps(session.to_dict(), ensure_ascii=False)))

    def create(self) -> TestSession:
        session = TestSession(bank=self.bank)
        with self._transaction() as db:
            db.execute("DELETE FROM sessions WHERE last_seen < ?", (time.time() - KEEP_FOR,))
            db.execute("DELETE FROM sessions WHERE id IN "
                       "(SELECT id FROM sessions ORDER BY last_seen DESC LIMIT -1 OFFSET ?)",
                       (MAX_SESSIONS - 1,))
            self._write(db, session)
        return session

    @contextmanager
    def edit(self, session_id: str) -> Iterator[TestSession]:
        """Abre uma sessão e salva o que mudou. Se houver erro, nada é salvo."""
        with self._transaction() as db:
            row = db.execute("SELECT data FROM sessions WHERE id = ? AND last_seen >= ?",
                             (session_id, time.time() - KEEP_FOR)).fetchone()
            if row is None:
                raise SessionNotFound("Sessão não encontrada ou expirada.")
            try:
                session = TestSession.from_dict(self.bank, json.loads(row[0]))
            except KeyError:  # a questão foi retirada do banco em uma atualização
                raise SessionNotFound("Este teste usa uma questão que não existe mais.") from None
            yield session
            self._write(db, session)
