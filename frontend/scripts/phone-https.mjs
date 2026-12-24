// A secure address of the website for a phone on the same Wi-Fi: https://<this computer's address>:3443
// A phone's browser gives the microphone only to a secure page. The certificate is made here and belongs to nobody, so the
// phone warns once ("not private"): choose "Show details", then "visit this website". Only for testing: the live site has a real one.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import http from "node:http";
import https from "node:https";
import { networkInterfaces, tmpdir } from "node:os";
import { join } from "node:path";

const SITE = { host: "localhost", port: Number(process.env.SITE_PORT ?? 3000) };
const PORT = Number(process.env.PORT ?? 3443);
const addresses = Object.values(networkInterfaces()).flat().filter((a) => a.family === "IPv4" && !a.internal).map((a) => a.address);

const dir = mkdtempSync(join(tmpdir(), "careline-https-"));
const [key, cert] = [join(dir, "key.pem"), join(dir, "cert.pem")];
execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30", "-keyout", key, "-out", cert, "-subj", "/CN=CareLine test",
  "-addext", `subjectAltName=${["127.0.0.1", ...addresses].map((a) => `IP:${a}`).join(",")},DNS:localhost`], { stdio: "ignore" });

const forward = (req) => ({ ...SITE, method: req.method, path: req.url, headers: { ...req.headers, "x-forwarded-proto": "https", "x-forwarded-host": req.headers.host } });
const server = https.createServer({ key: readFileSync(key), cert: readFileSync(cert) }, (req, res) => {
  const to = http.request(forward(req), (from) => {
    res.writeHead(from.statusCode, from.headers);
    from.pipe(res);
  });
  to.on("error", () => res.writeHead(502).end("The website is not running on this computer."));
  req.pipe(to);
});
server.on("upgrade", (req, socket, head) => {
  const to = http.request(forward(req));
  to.on("upgrade", (from, other, first) => {
    socket.write(`HTTP/1.1 101 Switching Protocols\r\n${Object.entries(from.headers).map(([k, v]) => `${k}: ${v}`).join("\r\n")}\r\n\r\n`);
    if (first.length) socket.write(first);
    if (head.length) other.write(head);
    other.on("error", () => socket.destroy());
    socket.on("error", () => other.destroy());
    other.pipe(socket).pipe(other);
  });
  to.on("error", () => socket.destroy());
  to.end();
});
server.listen(PORT, () => addresses.forEach((a) => console.log(`On the phone: https://${a}:${PORT}`)));
