// First cloud task with @hexagon_ai/sdk 0.5.0 and a local control plane.
import { createHash, randomUUID } from 'node:crypto';
import { mkdir, rename, writeFile } from 'node:fs/promises';
import { setTimeout as wait } from 'node:timers/promises';
import { Hexagon } from '@hexagon_ai/sdk';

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
const folder = '.first-typescript';
try {
  await mkdir(folder, { mode: 0o700 });
} catch (error) {
  if ((error as NodeJS.ErrnoException).code === 'EEXIST')
    throw new Error('Inspect .first-typescript/journal.json and confirm cleanup before another trial.');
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
async function nextId(run: string, after = '0') {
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
  const cursor = await nextId(run);
  await save('disconnected', { cursor });
  await wait(3000);
  await save('reconnected', { resumed: await nextId(run, cursor) });
  const deadline = Date.now() + 600_000;
  for (;;) {
    const { state } = await client.run(run);
    if (state === 'completed') break;
    if (['cancelled', 'failed'].includes(state) || Date.now() >= deadline)
      throw new Error('Check the original Run in Console');
    await wait(2000);
  }
  const files = (await client.artifacts(run)).artifacts.filter(a => a.name === 'hello.txt');
  if (files.length !== 1) throw new Error('Expected one hello.txt');
  const [item] = files;
  const data = Buffer.from(await client.downloadArtifact(item.id));
  if (!data.equals(Buffer.from('Hello from Hexagon\n')) || data.length !== item.size ||
      createHash('sha256').update(data).digest('hex') !== item.sha256)
    throw new Error('Unexpected artifact');
  await save('closing', { artifact: item.id, sha256: item.sha256 });
  if ((await client.close(session)).state !== 'closed') throw new Error('Check cleanup in Console');
  await save('closed');
  const retained = await client.downloadArtifact(item.id);
  if (!data.equals(retained)) throw new Error('Retained bytes changed');
  await writeFile(folder + '/hello.txt', retained);
  await save('verified');
  console.log('hello.txt | 19 bytes | SHA-256 matched after close');
} catch (error) {
  console.error('Keep .first-typescript/journal.json. Check the Run and close the same Session in Console.');
  throw error;
}
