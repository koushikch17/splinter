// Runs copies of the machine, one after another, away from the page. When a copy takes the emulator down, the page
// starts this file anew.
import {Machine} from './machine.mjs';
let machine, states, lists;
onmessage = async ({data}) => {
  if (data.files) { machine = new Machine(data.files); await machine.ready; postMessage('ready'); return; }
  if (data.states) { ({states, lists} = data); return; }
  const values = data.base === 'sick' ? lists.healthy : lists.sick;
  await machine.become(states[data.base], data.words.map(n => [lists.at[n], values[n]]));
  const start = performance.now(), came = await machine.health(data.patience), took = performance.now() - start;
  await machine.v86.stop(); // a copy that hangs would go on using the processor
  postMessage({came, took, symptom: machine.symptom});
};
