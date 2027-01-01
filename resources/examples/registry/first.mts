// First cloud task with @hexagon_ai/sdk 0.5.0 and a local control plane.
import { createHash, randomUUID } from 'node:crypto';
import { lstat, mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { setTimeout as wait } from 'node:timers/promises';
import { homedir } from 'node:os';
import { resolve } from 'node:path';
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

const receiptLine = 'TypeScript | E2B | original Run complete | sandbox deleted | hello.txt verified after close';
const cleanup = 'File saved, but E2B cleanup is unconfirmed. Check the original Session in Console, then use --resume.';

async function deleted(client: Hexagon, session: string) {
  // This example uses one sandbox. Match the provider resource across pages.
  const created = new Set<string>(), removed = new Set<string>();
  for (let offset = 0; offset < 1000; offset += 100) {
    const page = await client.resourceOperations(100, offset);
    for (const op of page.operations) {
      if (op.session_id !== session || op.provider !== 'e2b' || !['create', 'delete'].includes(op.kind)) continue;
      const resource = op.provider_resource_id;
      if (op.state !== 'completed' || typeof resource !== 'string' || !resource.trim()) return false;
      (op.kind === 'create' ? created : removed).add(resource);
    }
    if (page.next_offset === null) break;
  }
  return created.size === 1 && removed.size === 1 && removed.has([...created][0]);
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

async function resume() {
  // Keep stdout independent of API payloads, private files and error text.
  let message = 'Check the private journal and the original workspace in Console.';
  try {
    const saved = JSON.parse(await readFile(folder + '/journal.json', 'utf8'));
    const { session, cursor = '0' } = saved;
    if (!session) return 'No saved Session ID. Check Sessions in Console before starting any new work.';
    if (typeof cursor !== 'string' || !/^[0-9]+$/.test(cursor)) return message;
    const client = await originalWorkspace(saved);
    let run = saved.run;
    if (!('run' in saved) && saved.phase === 'submitting') {
      message = 'Cannot confirm submission. Inspect the original Session in Console. Do not resubmit.';
      if (typeof saved.input !== 'string' || !saved.input || typeof saved.key !== 'string' ||
          !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(saved.key)) return message;
      const receipt = await client.request('GET', '/sessions/' + encodeURIComponent(session) + '/submission',
        undefined, { 'Idempotency-Key': saved.key });
      if (receipt.session_id !== session) return message;
      run = receipt.id;
    }
    if (typeof run !== 'string' || !run) return message;
    const task = await client.run(run);
    if (task.id !== run || task.session_id !== session) return message;
    if (!('run' in saved)) {
      if (!('input' in task) || task.input !== saved.input || Object.keys(task.origin ?? {}).length) return message;
      console.log('Found the original submission. No new Run was created.');
      message = 'Check the original Run in Console.';
    }
    if (['failed', 'cancelled'].includes(task.state))
      return 'The Run stopped. Inspect it and confirm cleanup in Console.';
    if (task.state !== 'completed')
      return 'The original Run is still pending. Check Console and use --resume when it finishes.';
    const resumed = await nextId(client, run, cursor);
    if ('resumed' in saved && resumed !== saved.resumed) return message;
    if ((await client.session(session)).state !== 'closed')
      return 'Run complete. Confirm the original Session is closed in Console, then use --resume.';
    message = 'Check the original E2B deletion in Console. Do not start another Session.';
    if (!await deleted(client, session)) return message;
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
  console.log(receiptLine);
  return null;
}

if (process.argv.length === 3 && process.argv[2] === '--resume') {
  const reason = await resume();
  if (reason) console.error(reason);
  process.exit(reason ? 1 : 0);
}

const command = 'node --experimental-strip-types first.mts';
const savedTrial = 'Keep ' + folder + ' private. Check the original Session in Console. ' +
  'To read the saved Run, use ' + command + ' --resume';
function stop(message: string): never {
  console.error(message);
  process.exit(1);
}
try {
  await lstat(folder);
  stop(savedTrial);
} catch (error) {
  if ((error as NodeJS.ErrnoException).code !== 'ENOENT') stop('Check the private directory permissions.');
}

type Connection = { id: string; kind: string; provider: string; enabled: boolean; status: string };
let client: Hexagon;
let rows: Connection[];
try {
  client = await Hexagon.local();
  rows = (await client.listConnections()).connections;
  if (!Array.isArray(rows) || rows.some(c => !c || typeof c.id !== 'string')) throw new Error();
} catch {
  stop('Cannot read this workspace. Start Hexagon locally, check HEXAGON_DATA_DIR and run --check again.');
}
const [action, sandbox, model] = process.argv.slice(2);
const checking = action === '--check' && process.argv.length === 3;
function ready(kind: string, provider: string) {
  const ids = rows.filter(c => c.kind === kind && c.provider === provider &&
    c.enabled === true && c.status === 'ready').map(c => c.id);
  if (ids.some(id => !/^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(id)))
    stop('Unexpected connection ID. Check the workspace in Console.');
  if (checking) console.log(provider, ids.length ? ids.join(' ') : 'Validate and enable a connection in Console.');
  return ids;
}
const sandboxes = ready('sandbox', 'e2b');
const models = ready('model', 'anthropic-compatible');
if (checking) {
  if (!sandboxes.length || !models.length) process.exit(1);
  if (sandboxes.length === 1 && models.length === 1) {
    console.log('Only run this if you allow sandbox code to read your model key. Provider charges may apply.');
    console.log(command, '--allow-guest-model-key', sandboxes[0], models[0]);
  } else {
    console.log('Choose one E2B ID and one model ID from the lists above. Check both in Console.');
  }
  process.exit(0);
}
if (action !== '--allow-guest-model-key' || process.argv.length !== 5 ||
    !sandboxes.includes(sandbox) || !models.includes(model))
  stop('Run --check and use the ready connection IDs in order. Never paste API keys.');
try {
  await mkdir(folder, { mode: 0o700 });
} catch (error) {
  if ((error as NodeJS.ErrnoException).code === 'EEXIST') stop(savedTrial);
  stop('Use an empty, writable private directory.');
}
const configured = process.env.HEXAGON_DATA_DIR;
const workspace = ['sdk-workspace', 'boxlite'].find(name =>
  configured && resolve(configured) === resolve(homedir(), '.hexagon', name));
const record = {
  workspace,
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

try {
  await save('creating');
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
  const started = performance.now();
  let last: string | undefined;
  let reportAt = started;
  const stages = new Map([
    ['queued', 'Queued'], ['provisioning', 'Preparing E2B'], ['running', 'Running'],
    ['waiting_approval', 'Review the approval in Console'],
    ['waiting_authorization', 'Review authorization in Console'],
    ['cancelling', 'Cancelling'],
  ]);
  for (;;) {
    const { state } = await client.run(run);
    if (state === 'completed') break;
    const now = performance.now();
    if (['cancelled', 'failed'].includes(state) || now - started >= 600_000)
      throw new Error('Check the original Run in Console');
    if (state !== last || now >= reportAt) {
      const stage = stages.get(state) ?? 'Check the Run in Console';
      console.log(stage + ' | ' + Math.floor((now - started) / 1000) + 's since reconnect');
      last = state;
      reportAt = now + 30_000;
    }
    await wait(2000);
  }
  const { item, data } = await download(client, run, session);
  await save('closing', { artifact: item.id, sha256: item.sha256 });
  if ((await client.close(session)).state !== 'closed') throw new Error('Check cleanup in Console');
  await save('closed');
  const retained = await client.downloadArtifact(item.id);
  if (!data.equals(retained)) throw new Error('Retained bytes changed');
  await writeFile(folder + '/hello.txt', retained, {flag: 'wx', mode: 0o600});
  console.log('hello.txt | 19 bytes | SHA-256 matched after close');
  if (!await deleted(client, session).catch(() => false)) stop(cleanup);
  await save('verified');
  console.log(receiptLine);
} catch {
  if (!('session' in record))
    stop('No saved Session ID. Keep the private journal and check Sessions in Console before starting any new work.');
  stop(savedTrial);
}
