import type { Metadata } from "next";
import Link from "next/link";
import { BlogShell } from "@/components/blog-shell";
import { ProlificCostCalculator } from "@/components/prolific-cost-calculator";

export const metadata: Metadata = {
  title: "Prolific cost calculator: what your study will really cost",
  description:
    "Free calculator for Prolific study costs. Enter your sample size, study length, and pay rate to get the full bill: participant rewards plus the 33.3% academic or 42.8% business service fee.",
  alternates: { canonical: "/prolific-cost-calculator" },
  openGraph: {
    type: "website",
    url: "/prolific-cost-calculator",
    title: "Prolific cost calculator: what your study will really cost",
    description:
      "How much does Prolific cost per participant? A free budget calculator covering rewards, service fees, and exclusion buffers.",
  },
};

const FAQ: Array<{ q: string; a: string }> = [
  {
    q: "How much does Prolific cost per participant?",
    a: "Participant reward (study minutes ÷ 60 × hourly rate) plus Prolific's service fee on top. A 10-minute study at the recommended $12/hour costs $2.00 in reward plus $0.67 fee on an academic account, or about $2.67 all-in per participant, before any VAT.",
  },
  {
    q: "What is Prolific's service fee?",
    a: "As of late 2026, Prolific charges 33.3% of participant rewards for academic and non-profit accounts and 42.8% for business accounts, charged on top of what participants receive. VAT may be added to the fee depending on your billing country. There is no subscription; you pay per study.",
  },
  {
    q: "What is the minimum payment on Prolific?",
    a: "Prolific enforces a minimum participant reward of £6.00 / $8.00 per hour, pro-rated to your study length, and recommends paying at least £9.00 / $12.00 per hour. Studies below the minimum cannot be published.",
  },
  {
    q: "Is Prolific more expensive than MTurk or CloudResearch?",
    a: "Usually somewhat, per participant. Prolific's minimum wage and fee structure price it above bare MTurk. Most academic researchers accept the premium for Prolific's pre-screened, higher-attention panel; CloudResearch Connect sits in between. The bigger cost difference is usually data quality: excluded responses are money spent on data you discard.",
  },
  {
    q: "How much should I budget for a pilot study?",
    a: "A common rule is 10% of your target sample or 30–50 participants, whichever is larger: enough to verify the survey works, not enough to estimate the effect size reliably. You can cut this cost further by pretesting with AI respondents first, so the human pilot starts from a survey that's already been debugged.",
  },
];

export default function ProlificCostCalculatorPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQ.map((f) => ({
      "@type": "Question",
      name: f.q,
      acceptedAnswer: { "@type": "Answer", text: f.a },
    })),
  };

  return (
    <BlogShell>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <div className="max-w-3xl mx-auto px-6 pt-16 pb-8">
        <p className="text-xs font-semibold uppercase tracking-wider text-blue-700 mb-3">Free tool</p>
        <h1 className="font-serif text-3xl sm:text-4xl font-bold text-slate-900 mb-3 leading-tight">
          Prolific cost calculator
        </h1>
        <p className="text-slate-600 mb-8 leading-relaxed">
          What will your study actually cost to field on Prolific? Enter your sample, study length,
          and pay rate. The calculator adds the service fee and an exclusion buffer so the number
          you budget is the number you&apos;ll spend.
        </p>

        <ProlificCostCalculator />

        <article className="max-w-2xl">
          <h2 className="font-serif text-2xl font-bold text-slate-900 mt-12 mb-3">
            How Prolific pricing works
          </h2>
          <p className="text-slate-700 leading-relaxed mb-4">
            Prolific has no subscription: you pay participant rewards plus a service fee on top.
            Rewards are set by you, subject to a minimum of £6.00 / $8.00 per hour pro-rated to your
            study length (Prolific recommends £9.00 / $12.00). The fee is{" "}
            <strong>33.3% of rewards for academic and non-profit accounts</strong> and{" "}
            <strong>42.8% for business accounts</strong>, per Prolific&apos;s published pricing as of
            November 2026. VAT may be added depending on your billing country.
          </p>
          <p className="text-slate-700 leading-relaxed mb-4">
            The line item people forget is the <strong>exclusion buffer</strong>: participants who
            fail attention checks, drop out, or return garbage still consumed recruiting time, and
            replacing them means recruiting more than your powered N. For where the rest of a study
            budget goes (and where it gets wasted), see{" "}
            <Link
              href="/blog/what-does-a-survey-study-cost"
              className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
            >
              what a behavioral study really costs
            </Link>
            . If you don&apos;t know your target N yet, start with the{" "}
            <Link
              href="/sample-size-calculator"
              className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
            >
              sample size calculator
            </Link>
            .
          </p>

          <div className="bg-blue-50 border border-blue-200 rounded-xl p-6 my-8">
            <p className="text-slate-800 leading-relaxed text-[15px]">
              <strong>Before you spend it:</strong> every participant who hits a broken branch or a
              dead manipulation is budget converted into data you&apos;ll exclude. Doppelganger runs
              AI respondents through your actual Qualtrics survey first (real randomizer, real skip
              logic) for roughly the cost of a single human participant, so the study you field is
              one that already works.{" "}
              <Link
                href="/"
                className="text-blue-700 hover:text-blue-800 underline underline-offset-2 font-medium"
              >
                Pretest your survey &rarr;
              </Link>
            </p>
          </div>

          <h2 className="font-serif text-2xl font-bold text-slate-900 mt-10 mb-4">
            Frequently asked questions
          </h2>
          {FAQ.map((f) => (
            <div key={f.q} className="mb-5">
              <h3 className="font-semibold text-slate-900 mb-1">{f.q}</h3>
              <p className="text-slate-700 leading-relaxed">{f.a}</p>
            </div>
          ))}

          <p className="text-xs text-slate-400 italic mt-8 border-t border-slate-200 pt-6">
            Fee rates and minimums reflect Prolific&apos;s published pricing as of November 2026 and
            can change. Confirm against{" "}
            <a
              href="https://www.prolific.com/calculator"
              target="_blank"
              rel="noopener noreferrer"
              className="underline underline-offset-2"
            >
              Prolific&apos;s own calculator
            </a>{" "}
            before budgeting. All figures USD; VAT not included.
          </p>
        </article>
      </div>
    </BlogShell>
  );
}
