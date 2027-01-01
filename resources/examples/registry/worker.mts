// Check twelve sample records with your own worker. No model or sandbox.
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { Hexagon } from '@hexagon_ai/sdk';

const folder = '.import-check';
const record = folder + '/job.json';
const timeline = folder + '/events.db';

async function watch(job: Awaited<ReturnType<Hexagon['tracked']>>, limit?: number) {
  // A new view includes saved rows. Keep the SDK's event IDs as strings.
  const rows = [];
  for await (const event of job.watch(timeline)) {
    if (event.type === 'import.checked') {
      rows.push(event.data);
      if (rows.length === limit) break;
    }
  }
  return rows;
}

async function start(client: Hexagon) {
  // Never create another job when the previous outcome is unclear.
  await mkdir(folder, { mode: 0o700 });
  const key = randomUUID();
  await writeFile(record, JSON.stringify({ key }));
  const job = await client.track('import-check', key);
  await writeFile(record + '.tmp', JSON.stringify({ key, run: job.id }));
  await rename(record + '.tmp', record);
  let disconnected = false;

  async function* check() {
    for (let row = 1; row <= 12; row++) {
      const sample = row === 11 ? '{"units":' : '{"units":1}';
      let valid = true;
      try {
        JSON.parse(sample);
      } catch {
        valid = false;
      }
      yield { row, valid };
      // The worker keeps going after the observer closes its SSE stream.
      if (row === 8) {
        try {
          disconnected = (await watch(job, 8)).length === 8;
        } catch {
          // Observer failure must not abort the import.
        }
        if (disconnected) console.log('Reader disconnected after 8 checks.');
      }
    }
  }

  await job.capture(check, { mapper: data => ({ type: 'import.checked', data }) });
  await job.finish();
  if (!disconnected) {
    console.error('Checks finished but the first reader failed. Use --resume to read the Run.');
    process.exitCode = 1;
    return;
  }
  console.log('Worker finished all 12 checks. Reopen with --resume.');
}

async function resume(client: Hexagon) {
  const saved = JSON.parse(await readFile(record, 'utf8'));
  assert(typeof saved.run === 'string' && saved.run);
  const job = await client.tracked(saved.run);
  const run = await client.externalRun(job.id);
  assert(run.executor === 'import-check' && run.external_id === saved.key);
  assert(run.id === saved.run && run.state === 'completed');
  const rows = await watch(job);
  assert.deepEqual(rows, Array.from({ length: 12 }, (_, i) => ({ row: i + 1, valid: i !== 10 })));
  console.log('Same Run. 12 checks. Row 11 has invalid JSON.');
}

const args = process.argv.slice(2);
if (args.length > 1 || (args.length && args[0] !== '--resume')) {
  console.error('Use no arguments to start or --resume to read the saved Run.');
  process.exitCode = 1;
} else {
  try {
    const client = await Hexagon.local();
    if (args.length) await resume(client);
    else if (existsSync(folder)) {
      console.error('Already started. Use --resume in this directory.');
      process.exitCode = 1;
    } else await start(client);
  } catch {
    console.error('Check the local workspace and .import-check. Keep both. Do not restart the worker.');
    process.exitCode = 1;
  }
}
