// Isolated PostgreSQL runtime. Only frozen runbooks and training notes enter this table.
import { PGlite } from '@electric-sql/pglite'
import { vector } from '@electric-sql/pglite-pgvector'
import { readFileSync } from 'node:fs'

const { docs, queries } = JSON.parse(readFileSync(0, 'utf8'))
const db = new PGlite({ extensions: { vector } })
await db.exec(
  'CREATE EXTENSION vector; CREATE TABLE corpus(id text primary key, body text, embedding vector(512))',
)
for (const [id, body, embedding] of docs) {
  await db.query('INSERT INTO corpus VALUES ($1,$2,$3)', [
    id,
    body,
    JSON.stringify(embedding),
  ])
}
const results = []
for (const [q, embedding] of queries) {
  const { rows } = await db.query(
    `SELECT id, ts_rank_cd(to_tsvector('english',body),to_tsquery('english',$1)) AS lexical,
    embedding <=> $2::vector AS distance FROM corpus ORDER BY id`,
    [q, JSON.stringify(embedding)],
  )
  results.push(rows)
}
await db.close()
console.log(JSON.stringify(results))
