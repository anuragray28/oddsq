// Example Node.js client for PMN API
// Usage: PMN_API_KEY=pmn_... node examples/api_client_node.js

const https = require('https');
const http = require('http');

const API_BASE = process.env.PMN_API_BASE || 'http://127.0.0.1:8000';
const API_KEY = process.env.PMN_API_KEY || '';

function fetchJson(path) {
  return new Promise((resolve, reject) => {
    const url = new URL(path, API_BASE);
    const client = url.protocol === 'https:' ? https : http;
    const options = {
      headers: {
        'Accept': 'application/json',
        ...(API_KEY ? { 'Authorization': `Bearer ${API_KEY}` } : {}),
      },
    };
    client.get(url, options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try {
          resolve(JSON.parse(data));
        } catch (e) {
          resolve(data);
        }
      });
    }).on('error', reject);
  });
}

async function main() {
  console.log('Signals:', JSON.stringify(await fetchJson('/api/v1/signals?limit=3'), null, 2));
  console.log('Homepage:', JSON.stringify(await fetchJson('/api/v1/homepage'), null, 2));
}

main().catch(console.error);
