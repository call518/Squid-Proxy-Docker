// HTTPS GET through the explicit proxy (CONNECT), using Node's default trust
// store plus NODE_EXTRA_CA_CERTS. Prints "status <code>" or "ERROR <code>".
const http = require('http');
const https = require('https');
const tls = require('tls');

const proxyHost = process.env.PROXY_HOST;
const target = new URL(process.env.TARGET_URL);

http.request({ host: proxyHost, port: 13128, method: 'CONNECT', path: `${target.hostname}:443` })
  .on('connect', (_res, socket) => {
    https.get({
      host: target.hostname,
      port: 443,
      path: target.pathname,
      createConnection: () => tls.connect({ socket, servername: target.hostname }),
    }, (res) => {
      console.log(`status ${res.statusCode}`);
      process.exit(0);
    }).on('error', (e) => {
      console.log(`ERROR ${e.code}`);
      process.exit(1);
    });
  })
  .on('error', (e) => {
    console.log(`ERROR ${e.code}`);
    process.exit(1);
  })
  .end();
