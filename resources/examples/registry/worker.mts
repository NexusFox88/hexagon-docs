// Check JSON Lines with your own worker. No model or sandbox.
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

class InputError extends Error {}

async function readSample() {
  if (process.stdin.isTTY) throw new InputError('Redirect a JSON Lines file with --stdin < sample.jsonl.');
  const chunks: Buffer[] = [];
  let bytes = 0;
  for await (const chunk of process.stdin) {
    bytes += chunk.length;
    if (bytes > 262144) throw new InputError('Sample exceeds 256 KiB.');
    chunks.push(chunk);
  }
  let text: string;
  try {
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(Buffer.concat(chunks));
  } catch {
    throw new InputError('Use UTF-8 input.');
  }
  const lines = (text.endsWith('\n') ? text.slice(0, -1) : text).split('\n');
  if (lines.length < 2 || lines.length > 100) throw new InputError('Use 2 to 100 lines.');
  return lines;
}

async function start(client: Hexagon, lines?: string[]) {
  const count = lines?.length ?? 12;
  const pause = lines ? Math.min(8, Math.floor(count / 2)) : 8;
  // Never create another job when the previous outcome is unclear.
  await mkdir(folder, { mode: 0o700 });
  const key = randomUUID();
  await writeFile(record, JSON.stringify({ key }));
  const job = await client.track('import-check', key);
  await writeFile(record + '.tmp', JSON.stringify({ key, run: job.id, count: lines?.length }));
  await rename(record + '.tmp', record);
  let disconnected = false;

  async function* check() {
    for (let row = 1; row <= count; row++) {
      const sample = row === 11 ? '{"units":' : '{"units":1}';
      let valid = true;
      try {
        JSON.parse(lines ? lines[row - 1] : sample);
      } catch {
        valid = false;
      }
      yield { row, valid };
      // The worker keeps going after the observer closes its SSE stream.
      if (row === pause) {
        try {
          disconnected = (await watch(job, pause)).length === pause;
        } catch {
          // Observer failure must not abort the import.
        }
        if (disconnected) console.log('Reader disconnected after ' + pause + (pause === 1 ? ' check.' : ' checks.'));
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
  console.log('Worker finished all ' + count + ' checks. Reopen with --resume.');
}

async function resume(client: Hexagon) {
  const saved = JSON.parse(await readFile(record, 'utf8'));
  assert(typeof saved.run === 'string' && saved.run);
  const job = await client.tracked(saved.run);
  const run = await client.externalRun(job.id);
  assert(run.executor === 'import-check' && run.external_id === saved.key);
  assert(run.id === saved.run && run.state === 'completed');
  const rows = await watch(job);
  if (Object.hasOwn(saved, 'count')) {
    assert(Number.isInteger(saved.count) && saved.count >= 2 && saved.count <= 100);
    assert.equal(rows.length, saved.count);
    const bad: number[] = [];
    for (const [index, item] of rows.entries()) {
      assert(item && typeof item === 'object' && 'row' in item && 'valid' in item);
      assert.deepEqual(Object.keys(item).sort(), ['row', 'valid']);
      assert.equal(item.row, index + 1);
      assert.equal(typeof item.valid, 'boolean');
      if (!item.valid) bad.push(index + 1);
    }
    console.log('Same Run. ' + rows.length + ' checks. Invalid JSON on lines: ' + (bad.join(', ') || 'none') + '.');
    return;
  }
  assert.deepEqual(rows, Array.from({ length: 12 }, (_, i) => ({ row: i + 1, valid: i !== 10 })));
  console.log('Same Run. 12 checks. Row 11 has invalid JSON.');
}

const args = process.argv.slice(2);
if (args.length > 1 || (args.length && args[0] !== '--resume' && args[0] !== '--stdin')) {
  console.error('Use no arguments for the demo, --stdin for JSON Lines or --resume to read.');
  process.exitCode = 1;
} else {
  try {
    const client = await Hexagon.local();
    if (args[0] === '--resume') await resume(client);
    else if (existsSync(folder)) {
      console.error('Already started. Use --resume in this directory.');
      process.exitCode = 1;
    } else if (args[0] === '--stdin') {
      let lines: string[] | undefined;
      try {
        lines = await readSample();
      } catch (error) {
        console.error(error instanceof InputError ? error.message : 'Cannot read input.');
        process.exitCode = 1;
      }
      if (lines) await start(client, lines);
    } else await start(client);
  } catch {
    console.error('Check the local workspace and .import-check. Keep both. Do not restart the worker.');
    process.exitCode = 1;
  }
}
