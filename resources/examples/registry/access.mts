// Read one retained report as two app users. Run after first.mts verifies the file and sandbox cleanup.
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { Hexagon } from '@hexagon_ai/sdk';

type Task = { owner: string; run?: string; session: string; cursor?: string;
  phase?: string; input?: string; key?: string;
  resumed?: string; artifact?: string; sha256?: string };
class AccessDenied extends Error {}

function reportReader(client: Hexagon, logins: Map<string, string>, task: Task) {
  // Both mappings live on the backend. Never take an owner or Run ID from a form.
  return async (login: string, part: 'progress' | 'file') => {
    if (!task.owner || logins.get(login) !== task.owner) throw new AccessDenied();
    const { session } = task;
    let run = task.run;
    if (!('run' in task) && task.phase === 'submitting') {
      assert(session && task.input && typeof task.key === 'string' &&
        /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(task.key));
      const receipt = await client.request('GET', '/sessions/' + encodeURIComponent(session) + '/submission',
        undefined, { 'Idempotency-Key': task.key });
      assert(receipt.session_id === session);
      run = receipt.id;
    }
    assert(typeof run === 'string' && run);
    const current = await client.run(run);
    assert(current.id === run && current.session_id === session && current.state === 'completed');
    if (!('run' in task))
      assert('input' in current && current.input === task.input && !Object.keys(current.origin ?? {}).length);
    const workspace = await client.session(session);
    assert(workspace.id === session && workspace.state === 'closed');
    if (part === 'progress') {
      const first = (await client.events(run)).events[0].id;
      // A crash before the first checkpoint leaves no saved cursor.
      let after = !('cursor' in task) && (task.phase === 'submitting' || task.phase === 'observing')
        ? first : task.cursor;
      assert(typeof after === 'string' && /^[0-9]+$/.test(after) && BigInt(after) > 0n);
      assert(first === after);
      const ids: string[] = [];
      for (let page = 0; page < 20; page++) {
        const { events } = await client.events(run, after);
        if (!events.length) {
          assert(ids.length && (!('resumed' in task) || task.resumed === ids[0]));
          return ids;
        }
        for (const { id } of events) {
          assert(typeof id === 'string' && /^[0-9]+$/.test(id) && BigInt(id) > BigInt(after));
          ids.push(id);
          after = id;
        }
      }
      throw new Error('Unexpected history length');
    }

    assert(part === 'file');
    const files = (await client.artifacts(run)).artifacts.filter(a => a.name === 'hello.txt');
    assert(files.length === 1);
    const [item] = files;
    assert(item.run_id === run && item.session_id === session && item.size === 19);
    assert(!('artifact' in task) || task.artifact === item.id);
    assert(!('sha256' in task) || task.sha256 === item.sha256);
    const data = Buffer.from(await client.downloadArtifact(item.id));
    assert(data.length === item.size && createHash('sha256').update(data).digest('hex') === item.sha256);
    return data;
  };
}

async function main() {
  // Stand-ins for your app's task row and authenticated sessions. No login endpoint.
  const saved = JSON.parse(await readFile('.first-typescript/journal.json', 'utf8'));
  const [old, bob, fresh] = [randomUUID(), randomUUID(), randomUUID()];
  const logins = new Map<string, string>([[old, 'alice'], [bob, 'bob']]);
  const read = reportReader(await Hexagon.local(), logins, { ...saved, owner: 'alice' });
  const before = await read(old, 'progress');
  logins.delete(old);
  for (const login of [old, bob]) {
    for (const part of ['progress', 'file'] as const) {
      await assert.rejects(read(login, part), AccessDenied);
    }
  }
  logins.set(fresh, 'alice');
  assert.deepEqual(await read(fresh, 'progress'), before);
  assert.deepEqual(await read(fresh, 'file'), Buffer.from('Hello from Hexagon\n'));
  console.log('Same events after sign-in. Old login and second user denied. File verified.');
}

try {
  await main();
} catch {
  console.error('Access check failed. Check the original directory, then run first.mts --resume.');
  process.exitCode = 1;
}
