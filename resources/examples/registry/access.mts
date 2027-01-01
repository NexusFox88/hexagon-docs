// Read one retained report as two app users. Run after first.mts verifies the file and sandbox cleanup.
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { once } from 'node:events';
import { homedir } from 'node:os';
import { resolve } from 'node:path';
import { Hexagon } from '@hexagon_ai/sdk';

type Task = { owner: string; run?: string; session: string; cursor?: string;
  phase?: string; input?: string; key?: string;
  resumed?: string; artifact?: string; sha256?: string };
class AccessDenied extends Error {}

function reportReader(client: Hexagon, logins: Map<string, string>, task: Task) {
  // Both mappings live on the backend. Never take an owner or Run ID from a form.
  let boundRun = task.run;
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
    // A later lookup must still identify the Run we first displayed.
    boundRun ??= run;
    assert.equal(run, boundRun);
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

function originalWorkspace(saved: { workspace?: unknown }) {
  // A journal can select only the two standard local directories, never a path or URL.
  if (!('workspace' in saved)) return Hexagon.local();
  const name = saved.workspace;
  if (name !== 'sdk-workspace' && name !== 'boxlite') {
    console.error('Unknown workspace in the journal. Check the original directory.');
    process.exit(1);
  }
  const directory = resolve(homedir(), '.hexagon', name);
  const configured = process.env.HEXAGON_DATA_DIR;
  if ((configured && resolve(configured) !== directory) ||
      (!configured && process.env.HEXAGON_LOCAL_DISCOVERY_FILE)) {
    console.error('Workspace mismatch. Check the original Console, then export HEXAGON_DATA_DIR="$HOME/.hexagon/' + name + '"');
    process.exit(1);
  }
  return Hexagon.local({ dataDirectory: directory });
}

async function main() {
  // The test issuer stands in for your sign-in provider. Tickets work once.
  const saved = JSON.parse(await readFile('.first-typescript/journal.json', 'utf8'));
  const tickets = new Map<string, string>(['alice', 'bob', 'alice'].map(user => [randomUUID(), user]));
  const logins = new Map<string, string>();
  const offered = new Map<string, string>();
  const task = { ...saved, owner: 'alice' };
  const read = reportReader(await originalWorkspace(saved), logins, task);
  let seen: string | null = null; // App state for this report, separate from the SDK journal.

  const server = createServer(async (req, res) => {
    const route = req.method + ' ' + req.url;
    function reply(status: number, body: string | Buffer = '') {
      res.writeHead(status, { 'Cache-Control': 'no-store' });
      res.end(body);
    }
    if (req.headers.host !== host || req.headers['x-trial'] !== 'report') return reply(400);
    if (route === 'POST /login') {
      const ticket = req.headers['x-ticket'];
      if (typeof ticket !== 'string') return reply(401);
      const user = tickets.get(ticket);
      if (!user) return reply(401);
      tickets.delete(ticket);
      const cookie = 'login=' + randomUUID();
      logins.set(cookie, user);
      res.setHeader('Set-Cookie', cookie + '; HttpOnly; SameSite=Strict; Path=/');
      return reply(204);
    }

    const cookie = req.headers.cookie;
    if (!cookie || !logins.has(cookie)) return reply(401);
    if (route === 'POST /logout') {
      logins.delete(cookie);
      offered.delete(cookie);
      return reply(204);
    }
    if (logins.get(cookie) !== task.owner) return reply(404);
    if (route === 'POST /report/seen') {
      // Accept only an event offered to this login for this report.
      const event = req.headers['x-event'];
      if (!event || event !== offered.get(cookie)) return reply(409);
      seen = event;
      return reply(204);
    }
    try {
      if (route === 'GET /report/events') {
        const ids = await read(cookie, 'progress');
        if (logins.get(cookie) !== task.owner) return reply(401);
        assert(Array.isArray(ids));
        offered.set(cookie, ids[0]);
        return reply(200, JSON.stringify({ ids, seen }));
      }
      if (route === 'GET /report/file') {
        const file = await read(cookie, 'file');
        if (logins.get(cookie) !== task.owner) return reply(401);
        assert(Buffer.isBuffer(file));
        return reply(200, file);
      }
      return reply(404);
    } catch {
      return reply(502);
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert(address && typeof address === 'object');
  const host = '127.0.0.1:' + address.port;

  async function request(method: string, path: string, status: number, cookie = '', headers = {}) {
    const response = await fetch('http://' + host + path, {
      method, redirect: 'error', signal: AbortSignal.timeout(30_000),
      headers: { 'X-Trial': 'report', Cookie: cookie, ...headers },
    });
    const body = Buffer.from(await response.arrayBuffer());
    assert(response.status === status && (status === 200 || body.length === 0));
    return { body, cookie: response.headers.get('set-cookie')?.split(';')[0] ?? '' };
  }

  async function login(ticket: string) {
    return (await request('POST', '/login', 204, '', { 'X-Ticket': ticket })).cookie;
  }

  try {
    const [first, second, again] = tickets.keys();
    const old = await login(first);
    await request('POST', '/login', 401, '', { 'X-Ticket': first });
    const before = JSON.parse((await request('GET', '/report/events', 200, old)).body.toString());
    assert.equal(before.seen, null);
    const mark = { 'X-Event': before.ids[0] };
    await request('POST', '/report/seen', 409, old, { 'X-Event': 'unknown' });
    await request('POST', '/report/seen', 204, old, mark);
    await request('POST', '/logout', 204, old);
    for (const [cookie, status] of [['', 401], [old, 401], [await login(second), 404]] as const) {
      await request('GET', '/report/events', status, cookie);
      await request('POST', '/report/seen', status, cookie, mark);
      await request('GET', '/report/file', status, cookie);
    }
    const fresh = await login(again);
    assert.notEqual(fresh, old);
    await request('POST', '/report/seen', 409, fresh, mark);
    const after = JSON.parse((await request('GET', '/report/events', 200, fresh)).body.toString());
    assert.deepEqual(after, { ids: before.ids, seen: before.ids[0] });
    assert.deepEqual((await request('GET', '/report/file', 200, fresh)).body, Buffer.from('Hello from Hexagon\n'));
  } finally {
    server.close();
    server.closeAllConnections();
  }
  console.log('HTTP 401 after logout. Bob got 404 on events, mark as seen and download.');
  console.log('Same events after sign-in. Old login and second user denied. File verified.');
}

try {
  await main();
} catch {
  console.error('Access check failed. Check loopback access, then run first.mts --resume in the original directory.');
  process.exitCode = 1;
}
