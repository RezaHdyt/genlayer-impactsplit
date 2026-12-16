// Deploy ImpactSplit to Studionet and exercise one full grant round.
// Uses the agent wallet in ~/.genlayer/wallet.json (never printed) as the
// funder; three throwaway applicant accounts are generated and funded with
// test GEN only. Evidence URLs are stable public pages used as fixtures
// (labelled as such in the README) — no new pages are published.
import fs from "fs";
import { createClient, createAccount, generatePrivateKey } from "genlayer-js";
import { studionet } from "genlayer-js/chains";

const GEN = 10n ** 18n;
const wallet = JSON.parse(
  fs.readFileSync(process.env.HOME + "/.genlayer/wallet.json", "utf8")
);
const funder = createAccount(wallet.privateKey);
const applicants = [0, 1, 2].map(() => createAccount(generatePrivateKey()));

const clientFor = (account) => createClient({ chain: studionet, account });
const funderClient = clientFor(funder);

const evidence = { network: "studionet", chainId: 61999, txs: {}, notes: [] };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const save = () =>
  fs.writeFileSync(
    new URL("./deployment.json", import.meta.url),
    JSON.stringify(evidence, null, 2)
  );
const plain = (v) =>
  JSON.parse(JSON.stringify(v, (k, x) => (typeof x === "bigint" ? x.toString() : x)));

async function withRetry(label, fn) {
  for (let attempt = 1; ; attempt++) {
    try {
      return await fn();
    } catch (e) {
      const msg = String(e.message || e);
      if (attempt >= 5 || !/nonce|queue|pending|429|rate/i.test(msg)) throw e;
      console.log(label, "retry", attempt, msg.slice(0, 140));
      await sleep(15000);
    }
  }
}

async function feesFor(client, address, functionName, args, value, label) {
  try {
    const est = await client.estimateTransactionFeesForWrite({
      address,
      functionName,
      args,
      value,
    });
    console.log(label, "feeValue", String(est.feeValue));
    return {
      distribution: est.distribution,
      feeValue: est.feeValue,
      ...(est.messageAllocations
        ? { messageAllocations: est.messageAllocations }
        : {}),
    };
  } catch (e) {
    console.log(label, "write fee estimate failed, using generic:", e.message?.slice(0, 160));
    const est = await client.estimateTransactionFees();
    console.log(label, "generic feeValue", String(est.feeValue));
    return { distribution: est.distribution, feeValue: est.feeValue };
  }
}

async function write(client, address, functionName, args, value = 0n, label) {
  const fees = await feesFor(client, address, functionName, args, value, label);
  const hash = await withRetry(label, () =>
    client.writeContract({ address, functionName, args, value, fees })
  );
  console.log(label, "tx", hash);
  evidence.txs[label] = hash;
  save();
  const receipt = await client.waitForTransactionReceipt({
    hash,
    waitUntil: "decided",
    interval: 5000,
    retries: 120,
  });
  console.log(label, "status", receipt.statusName || receipt.status);
  evidence[`${label}_status`] = receipt.statusName || String(receipt.status);
  save();
  return receipt;
}

console.log("funder", funder.address);
console.log(
  "funder balance",
  (await funderClient.getBalance({ address: funder.address })).toString()
);

// Fund throwaway applicants with 0.05 test GEN each (apply tx fees only).
for (let i = 0; i < applicants.length; i++) {
  const hash = await withRetry(`fund_applicant_${i + 1}`, () =>
    funderClient.sendTransaction({ to: applicants[i].address, value: GEN / 20n })
  );
  console.log(`fund applicant ${i + 1}`, applicants[i].address, hash);
  evidence.txs[`fund_applicant_${i + 1}`] = hash;
  save();
  await sleep(3000);
}

// Deploy
const code = fs.readFileSync(
  new URL("../contracts/impact_split.py", import.meta.url),
  "utf8"
);
let deployFees;
try {
  const est = await funderClient.estimateTransactionFees();
  deployFees = { distribution: est.distribution, feeValue: est.feeValue };
  console.log("deploy feeValue", String(est.feeValue));
} catch (e) {
  console.log("deploy fee estimate failed, sending without:", e.message?.slice(0, 160));
}
const deployHash = await withRetry("deploy", () =>
  funderClient.deployContract({ code, args: [], fees: deployFees })
);
console.log("deploy tx", deployHash);
evidence.txs.deploy = deployHash;
save();
const deployReceipt = await funderClient.waitForTransactionReceipt({
  hash: deployHash,
  waitUntil: "decided",
  interval: 5000,
  retries: 120,
});
console.log("deploy status", deployReceipt.statusName || deployReceipt.status);
const contractAddress =
  deployReceipt.contractAddress ||
  deployReceipt.recipient ||
  deployReceipt.data?.contract_address;
console.log("contract", contractAddress);
evidence.contract = contractAddress;
evidence.deploy_status = deployReceipt.statusName || String(deployReceipt.status);
save();
if (!contractAddress) process.exit(1);

// Round: 0.3 GEN pool, 40% cap, 7-minute application window.
const DURATION = 420;
const createdAt = Math.floor(Date.now() / 1000);
await write(
  funderClient,
  contractAddress,
  "create_round",
  [
    "Open documentation impact (fixture round)",
    "Fund public-good documentation and education pages. Score documented public benefit, depth and clarity of the material, and evidence it is maintained for public use. Placeholder or content-free pages score zero.",
    BigInt(DURATION),
    4000n,
  ],
  (3n * GEN) / 10n,
  "create_round"
);

const fixtures = [
  ["Free software philosophy (fixture)", "https://www.gnu.org/philosophy/free-sw.html"],
  ["Example domains documentation (fixture)", "https://www.iana.org/help/example-domains"],
  ["Placeholder page (fixture)", "https://example.com/"],
];
for (let i = 0; i < applicants.length; i++) {
  await write(
    clientFor(applicants[i]),
    contractAddress,
    "apply",
    ["is-1", fixtures[i][0], fixtures[i][1]],
    0n,
    `apply_${i + 1}`
  );
}

const roundBefore = plain(
  await funderClient.readContract({
    address: contractAddress,
    functionName: "get_round",
    args: ["is-1"],
  })
);
console.log("round before judging", JSON.stringify(roundBefore));
evidence.round_before_judging = roundBefore;
save();

const waitMs = (Number(roundBefore.deadline) + 10) * 1000 - Date.now();
if (waitMs > 0) {
  console.log("waiting for deadline, ms", waitMs);
  await sleep(waitMs);
}

let judgeReceipt = await write(
  funderClient,
  contractAddress,
  "judge_round",
  ["is-1"],
  0n,
  "judge_round"
);
if (/ERROR/i.test(String(judgeReceipt.statusName || ""))) {
  evidence.notes.push(
    "First judge_round FINISHED_WITH_ERROR; state stayed OPEN, retrying once."
  );
  save();
  judgeReceipt = await write(
    funderClient,
    contractAddress,
    "judge_round",
    ["is-1"],
    0n,
    "judge_round_retry"
  );
}

// Wait for finalization of the judging tx, then read the settled state.
try {
  const fin = await funderClient.waitForTransactionReceipt({
    hash: evidence.txs.judge_round_retry || evidence.txs.judge_round,
    waitUntil: "finalized",
    interval: 10000,
    retries: 60,
  });
  console.log("judge finalized status", fin.statusName || fin.status);
  evidence.judge_finalized_status = fin.statusName || String(fin.status);
} catch (e) {
  console.log("finalized wait failed:", e.message?.slice(0, 200));
  evidence.notes.push(`finalized wait failed: ${e.message?.slice(0, 200)}`);
}
save();

const round = plain(
  await funderClient.readContract({
    address: contractAddress,
    functionName: "get_round",
    args: ["is-1"],
  })
);
const apps = plain(
  await funderClient.readContract({
    address: contractAddress,
    functionName: "get_applications",
    args: ["is-1", 0n, 10n],
  })
);
console.log("round", JSON.stringify(round, null, 2));
console.log("applications", JSON.stringify(apps, null, 2));
evidence.round = round;
evidence.applications = apps;
evidence.funder = funder.address;
evidence.applicant_addresses = applicants.map((a) => a.address);

// Arithmetic check: payouts + returned == pool; each payout <= 40% cap.
const pool = BigInt(round.pool);
const cap = (pool * BigInt(round.cap_bps)) / 10000n;
const payoutSum = apps.reduce((s, a) => s + BigInt(a.payout), 0n);
evidence.arithmetic = {
  pool: pool.toString(),
  cap_per_applicant: cap.toString(),
  payout_sum: payoutSum.toString(),
  returned_to_funder: String(round.returned_to_funder),
  payouts_plus_returned_equals_pool:
    payoutSum + BigInt(round.returned_to_funder) === pool,
  all_payouts_within_cap: apps.every((a) => BigInt(a.payout) <= cap),
};
console.log("arithmetic", JSON.stringify(evidence.arithmetic));
save();
console.log("saved deploy/deployment.json");
