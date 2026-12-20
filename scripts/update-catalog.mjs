import { mkdir, writeFile } from 'node:fs/promises';

const API = 'https://shikimori.io/api';
const headers = {
  Accept: 'application/json',
  'User-Agent': 'SoneePlay/1.0 (GitHub Pages anime catalog)'
};

async function getJson(path) {
  let lastError;
  for (let attempt = 1; attempt <= 4; attempt++) {
    try {
      const response = await fetch(API + path, { headers, signal: AbortSignal.timeout(25000) });
      if (response.status === 429 || response.status >= 500) {
        await new Promise(resolve => setTimeout(resolve, attempt * 1500));
        continue;
      }
      if (!response.ok) throw new Error(`Shikimori returned HTTP ${response.status} for ${path}`);
      return await response.json();
    } catch (error) {
      lastError = error;
      if (attempt < 4) await new Promise(resolve => setTimeout(resolve, attempt * 1500));
    }
  }
  throw lastError || new Error('Shikimori API unavailable');
}

const genres = await getJson('/genres');
const all = new Map();
for (let page = 1; page <= 10; page++) {
  const rows = await getJson(`/animes?limit=50&page=${page}&order=popularity`);
  if (!Array.isArray(rows)) throw new Error('Unexpected anime response');
  for (const anime of rows) if (anime?.id != null) all.set(String(anime.id), anime);
  if (rows.length < 50) break;
  await new Promise(resolve => setTimeout(resolve, 800));
}

const catalog = {
  updatedAt: new Date().toISOString(),
  source: 'Shikimori',
  genres: (genres || []).filter(g => g?.id != null && (g.russian || g.name))
    .map(g => ({ id: String(g.id), name: String(g.russian || g.name).trim() }))
    .filter(g => g.name),
  animes: [...all.values()]
};
await mkdir('data', { recursive: true });
await writeFile('data/catalog.json', JSON.stringify(catalog));
console.log(`Saved ${catalog.animes.length} anime and ${catalog.genres.length} genres`);
