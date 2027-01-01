// First cloud task with @hexagon_ai/sdk 0.5.0 and a local control plane.
import { createHash, randomUUID } from 'node:crypto';
import { lstat, mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { setTimeout as wait } from 'node:timers/promises';
import { Hexagon } from '@hexagon_ai/sdk';

const folder = '.first-typescript';

async function download(client: Hexagon, run: string, session: string) {
  const files = (await client.artifacts(run)).artifacts.filter(a => a.name === 'hello.txt');
  if (files.length !== 1) throw new Error('Expected one hello.txt');
  const [item] = files;
  if (item.run_id !== run || item.session_id !== session || item.size !== 19) throw new Error('Wrong artifact');
  const data = Buffer.from(await client.downloadArtifact(item.id));
  if (!data.equals(Buffer.from('Hello from Hexagon\n')) || data.length !== item.size ||
      createHash('sha256').update(data).digest('hex') !== item.sha256)
    throw new Error('Unexpected artifact');
  return { item, data };
}

async function resume() {
  // Keep stdout independent of API payloads, private files and error text.
  let message = 'Check the private journal and the original workspace in Console.';
  try {
    const saved = JSON.parse(await readFile(folder + '/journal.json', 'utf8'));
    const { run, session, cursor = '0' } = saved;
    if (!run || !session || typeof cursor !== 'string' || !/^[0-9]+$/.test(cursor)) return message;
    const client = await Hexagon.local();
    const task = await client.run(run);
    if (task.id !== run || task.session_id !== session) return message;
    if (['failed', 'cancelled'].includes(task.state))
      return 'The Run stopped. Inspect it and confirm cleanup in Console.';
    if (task.state !== 'completed')
      return 'The original Run is still pending. Check Console and use --resume when it finishes.';
    const resumed = await nextId(client, run, cursor);
    if ('resumed' in saved && resumed !== saved.resumed) return message;
    if ((await client.session(session)).state !== 'closed')
      return 'Run complete. Confirm the original Session is closed in Console, then use --resume.';
    message = 'Check the original E2B deletion in Console. Do not start another Session.';
    let deleted = false;
    for (let offset = 0; offset < 1000; offset += 100) {
      const page = await client.resourceOperations(100, offset);
      deleted = page.operations.some((op: Record<string, string>) =>
        op.session_id === session && op.provider === 'e2b' && op.kind === 'delete' && op.state === 'completed');
      if (deleted || page.next_offset === null) break;
    }
    if (!deleted) return message;
    message = 'Check the original hello.txt and the retained artifact in Console.';
    const { item, data } = await download(client, run, session);
    if (('artifact' in saved && saved.artifact !== item.id) ||
        ('sha256' in saved && saved.sha256 !== item.sha256)) return message;
    const path = folder + '/hello.txt';
    try {
      await writeFile(path, data, { flag: 'wx', mode: 0o600 });
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'EEXIST' ||
          !(await lstat(path)).isFile() || !data.equals(await readFile(path))) return message;
    }
  } catch {
    return message;
  }
  console.log('TypeScript | E2B | original Run complete | sandbox deleted | hello.txt verified after close');
  return null;
}

if (process.argv.length === 3 && process.argv[2] === '--resume') {
  const reason = await resume();
  if (reason) console.error(reason);
  process.exit(reason ? 1 : 0);
}

const client = await Hexagon.local();
type Connection = { id: string; kind: string; provider: string; enabled: boolean; status: string };
const rows: Connection[] = (await client.listConnections()).connections;
function ready(kind: string, provider: string) {
  const ids = rows.filter(c => c.kind === kind && c.provider === provider &&
    c.enabled && c.status === 'ready').map(c => c.id);
  console.log(provider, ids.length ? ids.join(' ') : 'Validate and enable a connection in Console.');
  return ids;
}
const sandboxes = ready('sandbox', 'e2b');
const models = ready('model', 'anthropic-compatible');
const [command, sandbox, model] = process.argv.slice(2);
if (command === '--check' && process.argv.length === 3)
  process.exit(sandboxes.length && models.length ? 0 : 1);
if (command !== '--allow-guest-model-key' || process.argv.length !== 5 ||
    !sandboxes.includes(sandbox) || !models.includes(model)) {
  console.error('Pass --check or --allow-guest-model-key SANDBOX_ID MODEL_ID.');
  process.exit(1);
}
try {
  await mkdir(folder, { mode: 0o700 });
} catch (error) {
  if ((error as NodeJS.ErrnoException).code === 'EEXIST')
    throw new Error('Use --resume to check the saved Run. Do not start a second trial.');
  throw error;
}
const record = {
  key: randomUUID(), sandbox, model,
  input: 'Use bash to export a file. Run exactly this command and report the byte count:\n' +
    "mkdir -p \"$HEXAGON_ARTIFACT_DIR\" && printf 'Hello from Hexagon\\n' > \"$HEXAGON_ARTIFACT_DIR/hello.txt\" && wc -c \"$HEXAGON_ARTIFACT_DIR/hello.txt\"",
};
async function save(phase: string, values = {}) {
  Object.assign(record, { phase }, values);
  await writeFile(folder + '/journal.tmp', JSON.stringify(record), { mode: 0o600 });
  await rename(folder + '/journal.tmp', folder + '/journal.json');
  console.log(phase);
}
async function nextId(client: Hexagon, run: string, after = '0') {
  for await (const event of client.stream(run, after)) {
    if (!event.id || BigInt(event.id) <= BigInt(after)) throw new Error('Cursor failed to advance');
    return event.id;
  }
  throw new Error('Missing event');
}

await save('creating');
try {
  const { id: session } = await client.createSession({
    harness: { id: 'pi', version: '1.5.2' }, sandbox_connection_id: sandbox,
    model_connection_id: model, credential_mode: 'sandbox', resources: { timeout_seconds: 600 },
  });
  await save('submitting', { session });
  const { id: run } = await client.submit(session, record.input, record.key);
  await save('observing', { run });
  const cursor = await nextId(client, run);
  await save('disconnected', { cursor });
  await wait(3000);
  await save('reconnected', { resumed: await nextId(client, run, cursor) });
  const deadline = Date.now() + 600_000;
  for (;;) {
    const { state } = await client.run(run);
    if (state === 'completed') break;
    if (['cancelled', 'failed'].includes(state) || Date.now() >= deadline)
      throw new Error('Check the original Run in Console');
    await wait(2000);
  }
  const { item, data } = await download(client, run, session);
  await save('closing', { artifact: item.id, sha256: item.sha256 });
  if ((await client.close(session)).state !== 'closed') throw new Error('Check cleanup in Console');
  await save('closed');
  const retained = await client.downloadArtifact(item.id);
  if (!data.equals(retained)) throw new Error('Retained bytes changed');
  await writeFile(folder + '/hello.txt', retained);
  await save('verified');
  console.log('hello.txt | 19 bytes | SHA-256 matched after close');
} catch (error) {
  console.error('Keep .first-typescript/journal.json. Use --resume and check cleanup in Console.');
  throw error;
}
