// SEATS-1: reserve seats for an event. Node.js only, no packages.
//   node server.mjs PORT     serves on 127.0.0.1 until it is stopped
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';

const SEATS = 6;
const MOST_PER_ORDER = 4;
const page = readFileSync(new URL('./index.html', import.meta.url));
const left = new Map(); // event name -> seats left; an unknown event starts with all of them

function reserve(event, seats) {
  const free = left.get(event) ?? SEATS;
  if (!Number.isInteger(seats) || seats < 1 || seats > MOST_PER_ORDER) {
    return [400, { error: `Reserve 1 to ${MOST_PER_ORDER} seats.`, left: free }];
  }
  if (seats > free) return [409, { error: `Only ${free} left.`, left: free }];
  left.set(event, free - seats);
  return [201, { reserved: seats, left: free - seats }];
}

async function handle(request, response) {
  const { pathname } = new URL(request.url, 'http://127.0.0.1');
  const send = (status, body) => response
    .writeHead(status, { 'content-type': 'application/json' })
    .end(JSON.stringify(body));
  if (request.method === 'GET' && pathname === '/') {
    return response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(page);
  }
  const event = /^\/events\/([\w-]+)$/.exec(pathname)?.[1];
  if (!event) return send(404, { error: 'Not found.' });
  if (request.method === 'GET') return send(200, { left: left.get(event) ?? SEATS });
  if (request.method !== 'POST') return send(405, { error: 'Not allowed.' });
  let text = '';
  for await (const chunk of request) text += chunk;
  let seats;
  try { seats = JSON.parse(text).seats; } catch { /* reserve() refuses undefined */ }
  return send(...reserve(event, seats));
}

createServer(handle).listen(Number(process.argv[2]), '127.0.0.1');
