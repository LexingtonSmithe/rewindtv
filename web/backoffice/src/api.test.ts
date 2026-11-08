import { afterEach, describe, expect, it } from 'vitest';
import { ApiError, getListings, postSave, useFetch } from './api';

function answering(status: number, body: unknown, seen: { url?: string; init?: RequestInit } = {}): void {
  useFetch(async (url, init) => {
    seen.url = String(url);
    seen.init = init;
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  });
}

afterEach(() => useFetch((...args) => fetch(...args)));

describe('calling the server', () => {
  it('asks a GET with its query', async () => {
    const seen: { url?: string } = {};
    answering(200, { candidates: [] }, seen);
    await getListings('show', 'Red Dwarf', 1988);
    expect(seen.url).toBe('/api/listings?kind=show&name=Red+Dwarf&year=1988');
  });

  it('leaves out what isn’t given', async () => {
    const seen: { url?: string } = {};
    answering(200, { candidates: [] }, seen);
    await getListings('film', 'Zulu');
    expect(seen.url).toBe('/api/listings?kind=film&name=Zulu');
  });

  it('posts JSON', async () => {
    const seen: { init?: RequestInit } = {};
    answering(200, { title_key: 'tmdb-film:879', outcome: 'added' }, seen);
    const got = await postSave({ link: 'hook', kind: 'film' });
    expect(got.title_key).toBe('tmdb-film:879');
    expect(seen.init?.method).toBe('POST');
    expect((seen.init?.headers as Record<string, string>)['Content-Type']).toBe('application/json');
  });

  it('turns a refusal into an ApiError with its problems', async () => {
    answering(422, { problems: [{ field: 'rating', message: "rating R isn't in the list" }] });
    const err = await postSave({ link: 'hook', kind: 'film' }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(422);
    expect((err as ApiError).problems[0]?.field).toBe('rating');
  });

  it('turns the write lock held elsewhere into its message', async () => {
    answering(409, { error: 'The database is being written by `schedule`', holder: { command: 'schedule' } });
    const err = (await postSave({ link: 'hook', kind: 'film' }).catch((e: unknown) => e)) as ApiError;
    expect([err.status, err.message]).toEqual([409, 'The database is being written by `schedule`']);
  });
});
