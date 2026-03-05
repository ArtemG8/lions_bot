import asyncpg

from config.config import conf


class Database:
    def __init__(self):
        self._pool: asyncpg.Pool | None = None

    async def create_pool(self) -> None:
        if self._pool is not None:
            return

        self._pool = await asyncpg.create_pool(
            host=conf.DB_HOST,
            port=int(conf.DB_PORT),
            database=conf.DB_NAME,
            user=conf.DB_USER,
            password=conf.DB_PASS,
        )

    async def close_pool(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    @property
    def pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("Connection pool is not initialized. Call create_pool() first.")
        return self._pool

    async def fetch(self, query: str, *args):
        async with self.pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def fetchrow(self, query: str, *args):
        async with self.pool.acquire() as conn:
            return await conn.fetchrow(query, *args)

    async def execute(self, query: str, *args):
        async with self.pool.acquire() as conn:
            return await conn.execute(query, *args)


db = Database()


