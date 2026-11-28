// Bradbury Phase 3 helper for CouponCover (genlayer-js 2.1.0), used by tools/live_bradbury.py and
// tools/verify_bradbury.py. Based on launch-claim-checker/tools/bradbury3/gl.mjs (the Phase 3 helper of its
// 26 Nov 2026 run); new here: an internal-message fee allocation for the contract's own on='finalized'
// message (confirm_outcome), free checks (schema, simulate, deploy dry run, fees) and a plain GEN transfer
// that waits for its receipt. Usage:
//   npm ci                 (in this folder)
//   BRADBURY_KEY_FILE=/path/to/key node gl.mjs deploy <contract.py> '<json args>' [dry]
//   BRADBURY_KEY_FILE=... node gl.mjs write <address> <fn> '<json args>' <value wei> <payees,comma,separated> [internal]
//   BRADBURY_KEY_FILE=... node gl.mjs read <address> <fn> '<json args>'
//   BRADBURY_KEY_FILE=... node gl.mjs simulate <address> <fn> '<json args>' <value wei>     (gen_call, nothing sent)
//   BRADBURY_KEY_FILE=... node gl.mjs schema <contract.py>                                 (the node loads the code, nothing sent)
//   BRADBURY_KEY_FILE=... node gl.mjs fees [internal <address>]                            (the fee deposit a write would carry)
//   BRADBURY_KEY_FILE=... node gl.mjs tx <hash> | balance <address> | whoami | chain
//   BRADBURY_KEY_FILE=... node gl.mjs transfer <to> <value wei> <gas price wei>            (plain GEN transfer, 21000 gas)
//   BRADBURY_KEY_FILE=... node gl.mjs gasprice [to]                                         (gas price and a transfer's gas)
// Prints JSON lines. The key is read from a file and never printed.
// withdraw(): pass your own address as the only payee: the transaction then carries an external-message fee
// allocation for the transfer to you. internal: the transaction carries an internal-message allocation for one
// confirm_outcome message from the contract to itself, sent once the transaction is finalized.
import fs from "node:fs";
import { createClient, createAccount, MessageType, encodeExternalMessageFeeParams, encodeInternalMessageFeeParams,
  deriveInternalMessageCallKey } from "genlayer-js";
import { testnetBradbury } from "genlayer-js/chains";

// Dry run of a deploy or write (last argument "dry"): every request goes out as usual except the signed
// transaction, which is refused here before it leaves; the SDK's gas estimate for the envelope is reported.
// The new run wallets hold no GEN, so the estimate is asked for from GL_ESTIMATE_FROM (an address that holds
// some, only named in the eth_estimateGas read; nothing is signed for it).
const DRY = process.argv[process.argv.length - 1] === "dry";
const DRY_LOG = {};
if (DRY) {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    let body;
    try { body = JSON.parse(init?.body ?? ""); } catch { return realFetch(input, init); }
    const one = Array.isArray(body) ? null : body;
    if (one && (one.method === "eth_sendRawTransaction" || one.method === "eth_sendTransaction")) {
      DRY_LOG.refused = one.method;
      return new Response(JSON.stringify({ jsonrpc: "2.0", id: one.id, error: { code: -32000, message: "dry run: not sent" } }), { headers: { "content-type": "application/json" } });
    }
    if (one && one.method === "eth_estimateGas" && process.env.GL_ESTIMATE_FROM) {
      DRY_LOG.calldata_bytes = (String(one.params?.[0]?.data || "").length - 2) / 2;
      one.params[0].from = process.env.GL_ESTIMATE_FROM;
      const r = await realFetch(input, { ...init, body: JSON.stringify(one) });
      const j = await r.clone().json();
      DRY_LOG.estimateGas = j.result ? BigInt(j.result).toString() : j.error;
      return r;
    }
    return realFetch(input, init);
  };
}
if (!process.env.BRADBURY_KEY_FILE) { console.log(JSON.stringify({ ok: false, error: "set BRADBURY_KEY_FILE" })); process.exit(1); }
const key = fs.readFileSync(process.env.BRADBURY_KEY_FILE, "utf8").trim();
const account = createAccount(key.startsWith("0x") ? key : "0x" + key);
// Transactions go through the chain RPC of genlayer-js's Phase 3 preset (rpc.testnet-chain.genlayer.com); contract
// reads (gen_call) through the Phase 3 public node (launch-claim-checker's finding of 26 Nov 2026).
const READ_RPC = process.env.GL_READ_RPC || "https://rpc.bradbury.genlayer.com";
const TX_RPC = process.env.GL_TX_RPC || testnetBradbury.rpcUrls.default.http[0];
const client = createClient({ chain: { ...testnetBradbury, rpcUrls: { default: { http: [TX_RPC] } } }, account });
const reader = createClient({ chain: { ...testnetBradbury, rpcUrls: { default: { http: [READ_RPC] } } }, account });
const [cmd, a1, a2, a3, a4, a5, a6] = process.argv.slice(2);
const PAYOUT_GAS = 100000n, PAYOUT_GAS_PRICE = 1000000000n;
const big = (_, v) => (typeof v === "bigint" ? v.toString() : v);
const out = (o) => console.log(JSON.stringify(o, big));

// The internal message is a transaction of its own (confirm_outcome, deterministic): its fee parameters are the
// network's default distribution for one plain write, and its budget is that distribution's fee value.
async function internalAllocation(contract) {
  const child = await client.estimateTransactionFees();
  const d = child.distribution;
  return { messageType: MessageType.Internal, onAcceptance: false, recipient: contract, callKey: deriveInternalMessageCallKey("confirm_outcome"),
    budget: child.feeValue, feeParams: encodeInternalMessageFeeParams({ leaderTimeunitsAllocation: d.leaderTimeunitsAllocation,
      validatorTimeunitsAllocation: d.validatorTimeunitsAllocation, appealRounds: d.appealRounds, executionBudgetPerRound: d.executionBudgetPerRound,
      rotations: d.rotations, maxPriceGenPerTimeUnit: d.maxPriceGenPerTimeUnit, storageFeeMaxGasPrice: d.storageFeeMaxGasPrice,
      receiptFeeMaxGasPrice: d.receiptFeeMaxGasPrice }) };
}

async function feesFor(payees, internalTo) {
  const allocs = payees.map((p) => ({ messageType: MessageType.External, onAcceptance: false, recipient: p,
    budget: PAYOUT_GAS * PAYOUT_GAS_PRICE, callKey: "0x" + "00".repeat(32), feeParams: encodeExternalMessageFeeParams({ gasLimit: PAYOUT_GAS, maxGasPrice: PAYOUT_GAS_PRICE }) }));
  if (internalTo) allocs.push(await internalAllocation(internalTo));
  const e = await client.estimateTransactionFees(allocs.length ? { messageAllocations: allocs } : {});
  console.error("fee estimate (GEN):", Number(e.feeValue) / 1e18, "external payees:", payees.length, "internal:", internalTo ? 1 : 0);
  return { distribution: e.distribution, feeValue: e.feeValue, ...(allocs.length && { messageAllocations: e.messageAllocations }) };
}

async function receipt(hash) {
  return client.waitForTransactionReceipt({ hash, waitUntil: "decided", interval: 5000, retries: 240 });
}
function brief(r) {
  const o = {};
  for (const k of ["statusName", "status", "result", "resultName", "txExecutionResultName", "recipient", "txId"]) if (r?.[k] !== undefined) o[k] = r[k];
  return o;
}
try {
  if (cmd === "deploy") {
    const code = fs.readFileSync(a1, "utf8");
    const t0 = Date.now();
    const est = await client.estimateTransactionFees();
    console.error("fee estimate (GEN):", Number(est.feeValue) / 1e18);
    if (DRY) {
      let err = null;
      try { await client.deployContract({ code, args: JSON.parse(a2 || "[]"), leaderOnly: false, fees: est }); } catch (e) { err = String(e?.message || e).slice(0, 300); }
      const blk = await client.request({ method: "eth_getBlockByNumber", params: ["latest", false] });
      out({ ok: DRY_LOG.refused !== undefined, dry: true, feeValue: est.feeValue, code_bytes: Buffer.byteLength(code), ...DRY_LOG,
        block_gas_limit: BigInt(blk.gasLimit).toString(), stopped_with: err });
      process.exit(0);
    }
    const hash = await client.deployContract({ code, args: JSON.parse(a2 || "[]"), leaderOnly: false, fees: est });
    console.log(JSON.stringify({ sent: hash }));
    let r;
    try { r = await receipt(hash); } catch (e) { out({ ok: false, hash, error: String(e?.message || e).slice(0, 1500) }); process.exit(0); }
    out({ ok: true, hash, secs: Math.round((Date.now() - t0) / 1000), receipt: brief(r), raw: r });
  } else if (cmd === "write") {
    const t0 = Date.now();
    const payees = (a5 || "").split(",").filter(Boolean);
    const fees = await feesFor(payees, a6 === "internal" ? a1 : null);
    const hash = await client.writeContract({ address: a1, functionName: a2, args: JSON.parse(a3 || "[]"), value: BigInt(a4 || "0"), fees });
    console.log(JSON.stringify({ sent: hash, feeValue: fees.feeValue }, big));
    let r;
    try { r = await receipt(hash); } catch (e) { out({ ok: false, hash, error: String(e?.message || e).slice(0, 1500) }); process.exit(0); }
    out({ ok: true, hash, secs: Math.round((Date.now() - t0) / 1000), feeValue: fees.feeValue, receipt: brief(r), raw: r });
  } else if (cmd === "read") {
    out({ ok: true, result: await reader.readContract({ address: a1, functionName: a2, args: JSON.parse(a3 || "[]") }) });
  } else if (cmd === "simulate") {
    const fees = await feesFor([], null);
    const r = await reader.simulateWriteContract({ address: a1, functionName: a2, args: JSON.parse(a3 || "[]"), value: BigInt(a4 || "0"), fees });
    out({ ok: true, result: r });
  } else if (cmd === "schema") {
    const code = fs.readFileSync(a1, "utf8");
    out({ ok: true, result: await reader.getContractSchemaForCode(code) });
  } else if (cmd === "fees") {
    const plain = await client.estimateTransactionFees();
    const res = { ok: true, plain_feeValue: plain.feeValue, distribution: plain.distribution };
    if (a1 === "internal") res.with_internal_feeValue = (await feesFor([], a2)).feeValue;
    res.with_one_payee_feeValue = (await feesFor([account.address], null)).feeValue;
    out(res);
  } else if (cmd === "gasprice") {
    out({ ok: true, result: BigInt(await client.request({ method: "eth_gasPrice" })).toString(),
      transfer_gas: (await client.estimateGas({ account, to: a1 || account.address, value: 1n })).toString() });
  } else if (cmd === "transfer") {
    // a plain transfer with its gas fixed (21000 at the given legacy gas price), so its cost is exact
    const hash = await client.sendTransaction({ to: a1, value: BigInt(a2), gas: 21000n, gasPrice: BigInt(a3), type: "legacy" });
    console.log(JSON.stringify({ sent: hash }));
    const r = await client.waitForTransactionReceipt({ hash, retries: 60, interval: 5000 }).catch(async () => null);
    out({ ok: true, hash, receipt: r ? { status: r.status ?? r.statusName, blockNumber: r.blockNumber } : null });
  } else if (cmd === "balance") {
    out({ ok: true, result: (await client.getBalance({ address: a1 })).toString() });
  } else if (cmd === "whoami") {
    out({ ok: true, address: account.address });
  } else if (cmd === "chain") {
    out({ ok: true, tx_rpc: TX_RPC, read_rpc: READ_RPC, tx_chain: await client.request({ method: "eth_chainId" }),
      read_chain: await reader.request({ method: "eth_chainId" }), tx_block: await client.request({ method: "eth_blockNumber" }) });
  } else if (cmd === "status") {
    const t = await client.getTransaction({ hash: a1 });
    out({ ok: true, result: { status: t.statusName, execution: t.txExecutionResultName, resultName: t.resultName } });
  } else if (cmd === "tx") {
    out({ ok: true, raw: await client.getTransaction({ hash: a1 }) });
  } else {
    out({ ok: false, error: `unknown command ${cmd}` });
    process.exit(1);
  }
} catch (e) {
  out({ ok: false, error: String(e?.message || e).slice(0, 1500) });
  process.exit(1);
}
