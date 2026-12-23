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

// List endpoint omits genre data, so enrich each anime with its detail record.
const animeRows = [...all.values()];
let completed = 0;
const enriched = new Array(animeRows.length);
const failedIndices = [];
let nextIndex = 0;
async function worker() {
  while (true) {
    const index = nextIndex++;
    if (index >= animeRows.length) return;
    const anime = animeRows[index];
    try {
      const detail = await getJson(`/animes/${anime.id}`);
      enriched[index] = {
        ...anime,
        genres: (detail?.genres || anime.genres || []).map(g => ({
          id: String(g.id ?? ''),
          name: String(g.russian || g.name || '').trim()
        })).filter(g => g.name)
      };
    } catch (error) {
      console.warn(`Could not load genres for anime ${anime.id}: ${error.message}`);
      enriched[index] = { ...anime, genres: anime.genres || [] };
      failedIndices.push(index);
    }
    completed++;
    if (completed % 25 === 0) console.log(`Loaded details for ${completed}/${animeRows.length}`);
    await new Promise(resolve => setTimeout(resolve, 180));
  }
}
await Promise.all(Array.from({ length: 4 }, () => worker()));

// Retry transient Shikimori failures one at a time after the parallel batch.
// This recovers genre metadata without increasing pressure on the API.
if (failedIndices.length) {
  console.log(`Retrying genre details for ${failedIndices.length} anime sequentially`);
  for (const index of failedIndices) {
    const anime = animeRows[index];
    try {
      const detail = await getJson(`/animes/${anime.id}`);
      enriched[index] = {
        ...anime,
        genres: (detail?.genres || anime.genres || []).map(g => ({
          id: String(g.id ?? ''),
          name: String(g.russian || g.name || '').trim()
        })).filter(g => g.name)
      };
    } catch (error) {
      console.warn(`Final genre retry failed for anime ${anime.id}: ${error.message}`);
    }
    await new Promise(resolve => setTimeout(resolve, 900));
  }
}

const uniqueGenres = new Map();
for (const genre of (genres || [])) {
  if (genre?.id == null) continue;
  const name = String(genre.russian || genre.name || '').trim();
  if (name && !uniqueGenres.has(name.toLocaleLowerCase('ru'))) {
    uniqueGenres.set(name.toLocaleLowerCase('ru'), { id: String(genre.id), name });
  }
}
const catalog = {
  updatedAt: new Date().toISOString(),
  source: 'Shikimori',
  genres: [...uniqueGenres.values()],
  animes: enriched
};
await mkdir('data', { recursive: true });
await writeFile('data/catalog.json', JSON.stringify(catalog));
console.log(`Saved ${catalog.animes.length} anime and ${catalog.genres.length} genres with genre metadata`);
