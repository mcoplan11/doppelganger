"use client";

import { useState } from "react";

// Prolific's published service fees (Nov 2026): 33.3% for academic/non-profit
// accounts, 42.8% for business accounts, charged on top of participant rewards.
const FEE_RATES: Record<string, number> = { academic: 0.333, business: 0.428 };

// Prolific's enforced minimum and recommended participant pay, in USD/hour.
const MIN_RATE = 8;
const RECOMMENDED_RATE = 12;

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="block text-sm font-medium text-slate-700 mb-1">{label}</span>
      {children}
    </label>
  );
}

const inputCls =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500";

export function ProlificCostCalculator() {
  const [participants, setParticipants] = useState("100");
  const [minutes, setMinutes] = useState("10");
  const [rate, setRate] = useState(String(RECOMMENDED_RATE));
  const [account, setAccount] = useState<"academic" | "business">("academic");
  const [bufferPct, setBufferPct] = useState("10");

  const n = Math.max(0, parseInt(participants) || 0);
  const mins = Math.max(0, parseFloat(minutes) || 0);
  const rateNum = Math.max(0, parseFloat(rate) || 0);
  const buffer = Math.max(0, parseFloat(bufferPct) || 0) / 100;
  const feeRate = FEE_RATES[account];

  const recruited = Math.ceil(n * (1 + buffer));
  const rewardPerHead = (mins / 60) * rateNum;
  const totalRewards = recruited * rewardPerHead;
  const fee = totalRewards * feeRate;
  const total = totalRewards + fee;
  const allInPerHead = recruited > 0 ? total / recruited : 0;

  const valid = n > 0 && mins > 0 && rateNum > 0;
  const belowMinimum = valid && rateNum < MIN_RATE;

  const money = (v: number) =>
    v.toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: v < 10 ? 2 : 0,
    });

  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-6 sm:p-8">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Field label="Participants needed">
          <input
            type="number"
            min="1"
            value={participants}
            onChange={(e) => setParticipants(e.target.value)}
            className={inputCls}
          />
        </Field>
        <Field label="Study length (minutes)">
          <input
            type="number"
            min="1"
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
            className={inputCls}
          />
        </Field>
        <Field label="Pay rate ($/hour)">
          <input
            type="number"
            min="0"
            step="0.5"
            value={rate}
            onChange={(e) => setRate(e.target.value)}
            className={inputCls}
          />
          <span className="flex gap-2 mt-1.5">
            <button
              type="button"
              onClick={() => setRate(String(MIN_RATE))}
              className={`text-xs rounded-full border px-2 py-0.5 ${
                rateNum === MIN_RATE
                  ? "border-blue-600 text-blue-700 bg-blue-50"
                  : "border-slate-300 text-slate-500 hover:border-slate-400"
              }`}
            >
              Minimum ($8/hr)
            </button>
            <button
              type="button"
              onClick={() => setRate(String(RECOMMENDED_RATE))}
              className={`text-xs rounded-full border px-2 py-0.5 ${
                rateNum === RECOMMENDED_RATE
                  ? "border-blue-600 text-blue-700 bg-blue-50"
                  : "border-slate-300 text-slate-500 hover:border-slate-400"
              }`}
            >
              Recommended ($12/hr)
            </button>
          </span>
        </Field>
        <Field label="Account type">
          <select
            value={account}
            onChange={(e) => setAccount(e.target.value as "academic" | "business")}
            className={inputCls}
          >
            <option value="academic">Academic / non-profit (33.3% fee)</option>
            <option value="business">Business (42.8% fee)</option>
          </select>
        </Field>
        <Field label="Exclusion buffer (%)">
          <input
            type="number"
            min="0"
            max="100"
            value={bufferPct}
            onChange={(e) => setBufferPct(e.target.value)}
            className={inputCls}
          />
          <span className="block text-xs text-slate-500 mt-1">
            Extra recruits to cover attention-check failures and dropouts.
          </span>
        </Field>
      </div>

      {belowMinimum && (
        <p className="mt-4 text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-4 py-2">
          Prolific enforces a minimum of $8/hour (£6/hour); studies paying below it can&apos;t be
          published.
        </p>
      )}

      <div className="mt-6 rounded-lg bg-slate-50 border border-slate-200 p-5">
        {valid ? (
          <>
            <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
              <div>
                <p className="text-sm text-slate-500">
                  Recruit (with {Math.round(buffer * 100)}% buffer)
                </p>
                <p className="text-2xl font-bold text-slate-900">
                  {recruited.toLocaleString()} people
                </p>
              </div>
              <div>
                <p className="text-sm text-slate-500">Reward per participant</p>
                <p className="text-2xl font-bold text-slate-900">{money(rewardPerHead)}</p>
              </div>
              <div>
                <p className="text-sm text-slate-500">Estimated total cost</p>
                <p className="text-3xl font-bold text-blue-700">{money(total)}</p>
              </div>
            </div>
            <p className="text-xs text-slate-500 mt-4">
              {money(totalRewards)} in participant rewards + {money(fee)} service fee (
              {(feeRate * 100).toFixed(1)}%) = {money(allInPerHead)} all-in per participant. VAT may
              apply to the fee depending on your country.
            </p>
          </>
        ) : (
          <p className="text-sm text-slate-600">
            Enter participants, study length, and pay rate to see the cost.
          </p>
        )}
      </div>
    </div>
  );
}
