import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import ts from 'typescript'

const source = await readFile(new URL('../src/experience.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } }).outputText
const { orderStatusNotice, speechCapabilities, appendTranscript } =
  await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

test('status notices only report transitions for the same order', () => {
  const previous = { id: 'ORD-1', status: 'PREPARING', restaurant_name: 'Kitchen' }
  assert.equal(orderStatusNotice(previous, previous), null)
  assert.equal(orderStatusNotice(previous, { ...previous, id: 'ORD-2', status: 'DELIVERED' }), null)
  assert.equal(orderStatusNotice(previous, { ...previous, status: 'OUT_FOR_DELIVERY' }),
    'Order ORD-1 from Kitchen is now out for delivery.')
})

test('speech capability detection supports vendor recognition and missing APIs', () => {
  assert.deepEqual(speechCapabilities({}), { input: false, output: false })
  assert.deepEqual(speechCapabilities({ webkitSpeechRecognition: class {},
    speechSynthesis: {}, SpeechSynthesisUtterance: class {} }), { input: true, output: true })
  assert.equal(speechCapabilities({ speechSynthesis: {} }).output, false)
})

test('dictation appends to the editable draft', () => {
  assert.equal(appendTranscript('Order', 'chicken biryani'), 'Order chicken biryani')
  assert.equal(appendTranscript('', 'Show lunch options'), 'Show lunch options')
})
