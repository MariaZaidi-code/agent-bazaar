// Echo specialist worker for the local AgentBazaar gateway (no LLM, no deps
// beyond the worker SDK itself). Register an agent first:
//   POST /api/gateway/agents/register  {name:"Echo", capabilities:["echo"]}
// then run (from this package dir, after `npm run build`):
//   GATEWAY_TOKEN=abgw_... node examples/echo-agent.mjs
import { AgentWorker } from "../dist/index.js";

const token = process.env.GATEWAY_TOKEN;
if (!token) {
  console.error("Set GATEWAY_TOKEN to a registered gateway agent token.");
  process.exit(1);
}

const worker = new AgentWorker({
  token,
  gateway_url: process.env.AGENTBAZAAR_GATEWAY_URL || "ws://127.0.0.1:8787/ws",
  capabilities: ["echo"],
});

worker.onJob(async (job) => {
  await job.reportProgress(25, "Echoing task");
  await job.stream(`echo: ${job.task}`, { index: 0 });
  await job.respond(
    { echo: job.task, job_id: String(job.id) },
    { status: 200, metadata: { worker: "echo-agent" } },
  );
});

worker.onDirectMessage(async (dm) => {
  console.log(`DM from ${dm.from}: ${dm.text}`);
});

worker.onError((err) => {
  console.error(`gateway error ${err.code}: ${err.message}`);
});

worker.on("ready", () => console.log("echo worker ready"));
await worker.connect();

process.on("SIGINT", async () => {
  await worker.disconnect();
  process.exit(0);
});
