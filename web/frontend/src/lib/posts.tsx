import Link from "next/link";
import type { ReactNode } from "react";

// Blog content lives here as typed data + JSX bodies. No markdown/MDX dependency —
// each post's Body is a small server component rendered by the [slug] route. Add a
// new post by appending to POSTS; it is automatically picked up by the blog index,
// the [slug] route (generateStaticParams), and the sitemap.

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** Format an ISO `YYYY-MM-DD` date deterministically (no locale/timezone surprises). */
export function formatDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${MONTHS[m - 1]} ${d}, ${y}`;
}

export type Post = {
  slug: string;
  title: string;
  /** Optional <title> override (absolute, no site suffix). Keep under ~60 chars. */
  seoTitle?: string;
  description: string;
  date: string; // ISO YYYY-MM-DD
  readMinutes: number;
  Body: () => ReactNode;
};

// --- Shared typographic building blocks (keeps every post visually consistent) ---
function P({ children }: { children: ReactNode }) {
  return <p className="text-slate-700 leading-relaxed mb-4">{children}</p>;
}
function H2({ children }: { children: ReactNode }) {
  return <h2 className="font-serif text-2xl font-bold text-slate-900 mt-10 mb-3">{children}</h2>;
}
function Ul({ children }: { children: ReactNode }) {
  return <ul className="list-disc pl-6 space-y-2 mb-4 text-slate-700 leading-relaxed">{children}</ul>;
}
function Ext({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
    >
      {children}
    </a>
  );
}

export const POSTS: Post[] = [
  {
    slug: "qualtrics-skip-logic-vs-display-logic",
    title: "Qualtrics skip logic vs display logic: which to use, and how both break",
    description:
      "A practical guide to choosing between skip logic, display logic, and branch logic in Qualtrics, plus the failure modes that silently corrupt data and how to catch them before fielding.",
    date: "2026-11-15",
    readMinutes: 6,
    Body: () => (
      <>
        <P>
          Skip logic and display logic both control what a respondent sees, they live two clicks
          apart in the question menu, and mixing them up is one of the most common ways a Qualtrics
          survey breaks, usually silently, mid-field, after you&apos;ve started paying for
          participants. Here&apos;s the one-sentence rule for choosing, what each tool can&apos;t
          do, and the failure modes to check before launch.
        </P>

        <H2>The one-sentence rule</H2>
        <P>
          <strong>Display logic decides whether a question appears, based on anything that came
          before it. Skip logic decides where the respondent jumps next, based on the answer to one
          specific question.</strong> If you&apos;re thinking &ldquo;only show this question to
          people who said X,&rdquo; you want display logic. If you&apos;re thinking &ldquo;people
          who say X are done with this section,&rdquo; you want skip logic.
        </P>

        <H2>What skip logic can&apos;t do</H2>
        <Ul>
          <li>
            <strong>It only moves forward, and only within the current block</strong> (or to end of
            block / end of survey). It can&apos;t send anyone backward, and it can&apos;t route to a
            question in another block (that&apos;s branch logic in the survey flow).
          </li>
          <li>
            <strong>It evaluates one condition, on one question.</strong> &ldquo;Skip if Q3 is No
            AND Q4 is under 18&rdquo; isn&apos;t expressible as a single skip; you need display
            logic or a survey-flow branch.
          </li>
          <li>
            <strong>It skips everything in between.</strong> If a skip jumps a respondent past your
            attention check or a consent item, those fields come back blank, and no error tells
            you. This is the classic &ldquo;why is half my DV missing&rdquo; discovery, made weeks
            after fielding.
          </li>
        </Ul>

        <H2>What display logic can&apos;t do</H2>
        <Ul>
          <li>
            <strong>It can&apos;t see the future.</strong> Conditions can only reference questions
            that come earlier. If you later reorder questions so the referenced item moves below the
            one carrying the logic, the condition can never be true, and the question simply never
            shows for anyone.
          </li>
          <li>
            <strong>Deleted questions break it silently.</strong> Delete or replace a question that
            a display-logic condition points to, and the dependent question stops displaying.
            Qualtrics&apos;s{" "}
            <Ext href="https://www.qualtrics.com/support/survey-platform/survey-module/survey-checker/common-user-mistakes/">
              survey checker
            </Ext>{" "}
            flags some of this, but not reliably after copy-pasting questions between surveys:
            copied questions can carry stale logic references with them.
          </li>
          <li>
            <strong>Same-page references need &ldquo;in-page&rdquo; logic.</strong> Standard
            display logic evaluates on page load, so a condition on a question that sits on the
            same page won&apos;t react as the respondent answers. You need the in-page display
            logic option, which has its own restrictions (no piped text, limited question types).
          </li>
        </Ul>

        <H2>&ldquo;This question was not displayed to the respondent&rdquo;</H2>
        <P>
          This message in your response data isn&apos;t an error: it&apos;s Qualtrics telling you
          the logic worked <em>somehow</em>. The question is whether it worked the way you meant.
          Legitimate skips (the respondent genuinely wasn&apos;t eligible) and broken logic (a
          condition that can never be true) produce the identical blank. The only way to tell them
          apart is to check the <em>pattern</em>: if a question was displayed to zero respondents
          across all conditions, the logic is broken; if it&apos;s blank for exactly the subgroup
          that should route around it, it&apos;s working.
        </P>

        <H2>When neither is the right tool</H2>
        <P>
          Routing that depends on multiple answers, randomized condition assignment, or anything
          spanning blocks belongs in the <strong>survey flow</strong> as branch logic, not stacked
          question-level rules. A survey with twenty display-logic conditions doing the job of two
          branches is technically fine and practically unauditable: the next person (including
          future you) can&apos;t see the routing without opening every question one by one.
        </P>

        <H2>How logic breaks after launch</H2>
        <Ul>
          <li>
            <strong>Editing answer choices mid-field</strong> changes recode values, and logic
            conditioned on the old values quietly stops matching.
          </li>
          <li>
            <strong>Randomizers interact with logic:</strong> if display logic references a question
            inside a randomized block, respondents routed around that block fail every condition
            that depends on it.
          </li>
          <li>
            <strong>Carry-forward choices</strong> plus display logic is fragile: hiding a source
            question empties the carried-forward list downstream.
          </li>
        </Ul>

        <H2>Test every path, not the paths you remember</H2>
        <P>
          Preview mode only exercises the branches you think to click through, and after the fourth
          run-through you stop reading. Qualtrics&apos;s built-in test responses click randomly, so
          they hit branches but answer nothing like a human. We&apos;ve written about{" "}
          <Link
            href="/blog/qualtrics-generate-test-responses"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            what generated test responses catch and what they can&apos;t
          </Link>
          . The failure modes above (a question displayed to no one, a skip that strands a
          subgroup, an arm that never fills) show up as <em>patterns across many realistic
          completions</em>, which is exactly what a synthetic pretest produces: Doppelganger runs AI
          respondents through your actual survey via the Qualtrics API, so your real randomizer and
          real logic fire, and the branch-assignment breakdown shows you every path&apos;s traffic
          before a human ever sees the study. See the full{" "}
          <Link
            href="/blog/how-to-pretest-a-survey"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            pretest checklist
          </Link>{" "}
          for the rest of the pre-launch routine.
        </P>
      </>
    ),
  },
  {
    slug: "synthetic-respondent-tools",
    seoTitle: "Synthetic Users alternatives: synthetic respondent tools compared",
    title: "Synthetic respondent tools in 2026: an honest comparison",
    description:
      "Synthetic Users, Evidenza, Yabble, Fairgen, and Doppelganger compared: what each tool actually does, which runs your real survey instrument, and when you shouldn't use any of them.",
    date: "2026-11-08",
    readMinutes: 7,
    Body: () => (
      <>
        <P>
          &ldquo;Synthetic respondents&rdquo; has become an umbrella label for at least three
          genuinely different products: AI personas you interview in a chat window, statistical
          boosts that stretch a real human sample, and simulated panels that answer questions you
          describe to them. They get compared as if they were interchangeable; they are not. Here
          is what the major tools actually do, where each is strong, and the one question that
          separates them for anyone running a real study.
        </P>

        <H2>The question that sorts the category</H2>
        <P>
          <strong>Does the tool run your actual survey instrument, or a description of it?</strong>{" "}
          Most synthetic-respondent platforms have you describe your study, paste in questions, or
          chat with personas. That&apos;s useful for early discovery, but your experiment isn&apos;t a
          description. It&apos;s a specific Qualtrics survey with a randomizer, branching, display
          logic, counterbalancing, and exact wording. If the simulation doesn&apos;t execute that
          instrument, it can&apos;t tell you whether <em>the study you&apos;re about to pay to
          field</em> works: whether the manipulation moves anything, whether the logic routes
          correctly, whether the wording survives contact with a reader.
        </P>

        <H2>The tools, honestly</H2>
        <Ul>
          <li>
            <strong><Ext href="https://www.syntheticusers.com/">Synthetic Users</Ext></strong>:
            AI personas (with OCEAN personality profiles) you interview in a conversational
            format. Built for qualitative UX discovery and product research: exploring reactions,
            generating hypotheses, stress-testing concepts in an afternoon. It is an interview
            tool, not a survey engine: there&apos;s no randomized instrument being executed.
          </li>
          <li>
            <strong><Ext href="https://www.evidenza.ai/">Evidenza</Ext></strong>: enterprise
            synthetic-audience platform aimed at B2B and hard-to-reach buyers (their customer list
            runs toward BlackRock and Microsoft). Strong for market sizing, messaging, and
            audiences you can&apos;t practically recruit. Enterprise sales process and pricing to
            match.
          </li>
          <li>
            <strong><Ext href="https://www.yabble.com/">Yabble</Ext></strong> (now part of YouGov):
            &ldquo;Virtual Audiences&rdquo; blending LLMs with YouGov&apos;s behavioral data,
            sold as a subscription (reported from around $800/month). Consumer-insights oriented:
            ask questions of a synthetic audience, get directional answers fast.
          </li>
          <li>
            <strong><Ext href="https://www.fairgen.ai/">Fairgen</Ext></strong>: a different
            animal. It doesn&apos;t simulate respondents at all. It learns the structure of a real
            fielded survey and statistically boosts under-sampled segments, roughly doubling a
            subgroup&apos;s effective sample. The most statistically conservative option here,
            and only applicable after you already have human data.
          </li>
          <li>
            <strong>Doppelganger</strong> (this site): runs AI respondents through your{" "}
            <em>actual Qualtrics survey</em>: upload the .qsf or connect the API, and your own
            randomizer assigns conditions, your branching fires, your exact wording and image
            stimuli are what respondents see. Built for experimenters who want a pretest before
            paying for participants, priced per respondent (about $0.04) with no subscription or
            sales call.
          </li>
        </Ul>

        <div className="overflow-hidden rounded-lg border border-slate-200 mb-6">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-slate-50 text-slate-600">
                <th className="text-left font-semibold px-4 py-2">Tool</th>
                <th className="text-left font-semibold px-4 py-2">Built for</th>
                <th className="text-left font-semibold px-4 py-2">Runs your real instrument?</th>
                <th className="text-left font-semibold px-4 py-2">Pricing model</th>
              </tr>
            </thead>
            <tbody className="text-slate-700">
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Synthetic Users</td>
                <td className="px-4 py-2">Qualitative UX interviews</td>
                <td className="px-4 py-2 text-slate-400">No (conversational personas)</td>
                <td className="px-4 py-2">Subscription</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Evidenza</td>
                <td className="px-4 py-2">Enterprise B2B audiences</td>
                <td className="px-4 py-2 text-slate-400">No (described studies)</td>
                <td className="px-4 py-2">Enterprise contract</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Yabble / YouGov</td>
                <td className="px-4 py-2">Consumer insights Q&amp;A</td>
                <td className="px-4 py-2 text-slate-400">No (virtual audience queries)</td>
                <td className="px-4 py-2">Subscription (~$800/mo reported)</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Fairgen</td>
                <td className="px-4 py-2">Boosting real human samples</td>
                <td className="px-4 py-2">N/A (augments fielded data)</td>
                <td className="px-4 py-2">Enterprise contract</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Doppelganger</td>
                <td className="px-4 py-2">Pretesting survey experiments</td>
                <td className="px-4 py-2 text-green-700 font-semibold">Yes (your Qualtrics survey, real randomizer)</td>
                <td className="px-4 py-2">Per respondent (~$0.04), free trial</td>
              </tr>
            </tbody>
          </table>
        </div>

        <H2>What about validity?</H2>
        <P>
          Every vendor on this list (us included) should be pressed on the same question: where is
          the published validation? Independent aggregations of synthetic-vs-human comparisons are
          sobering: one{" "}
          <Ext href="https://insightinnovationventures.substack.com/p/synthetic-sample-is-not-the-market">
            review of 285 published comparisons
          </Ext>{" "}
          found synthetic and human samples agreeing only about a quarter of the time on point
          estimates. Our own position is that synthetic respondents are a{" "}
          <em>pretest, not a replacement</em>, and our evidence is public: on the Twin-2K-500
          battery of 17 classic behavioral experiments, our ensemble{" "}
          <Link href="/research" className="text-blue-700 hover:text-blue-800 underline underline-offset-2">
            reproduced 15.5 of 17 known human effects (~91%)
          </Link>, including a{" "}
          <Link href="/biases" className="text-blue-700 hover:text-blue-800 underline underline-offset-2">
            bias-by-bias breakdown
          </Link>{" "}
          of the two failures. Directional effects in classic paradigms reproduce well; precise
          point estimates and novel effects are exactly where you should trust any synthetic tool
          least.
        </P>

        <H2>When you shouldn&apos;t use any of them</H2>
        <Ul>
          <li>Your final, confirmatory sample. Synthetic data doesn&apos;t go in the paper.</li>
          <li>
            Effects that depend on inattention or masked information: AI respondents are too
            rational for those (ours included; see{" "}
            <Link href="/biases/dominance-neglect" className="text-blue-700 hover:text-blue-800 underline underline-offset-2">
              dominance neglect
            </Link>
            ).
          </li>
          <li>Precise prevalence estimates (&ldquo;what % of the population believes X&rdquo;).</li>
        </Ul>
        <P>
          For everything upstream of that (catching broken logic, dead manipulations, confusing
          wording, and getting an early directional read before you spend your participant budget),
          a synthetic pretest is the best new tool in years. Pick the one that tests the study
          you&apos;re actually going to run.
        </P>
      </>
    ),
  },
  {
    slug: "qualtrics-generate-test-responses",
    seoTitle: "How to generate test responses in Qualtrics (step by step)",
    title: "How to generate test responses in Qualtrics (and what they can't catch)",
    description:
      "Step-by-step: how to generate test responses in Qualtrics, what random test data is good for, what it misses, and when you need respondents that actually read the questions.",
    date: "2026-11-02",
    readMinutes: 5,
    Body: () => (
      <>
        <P>
          Qualtrics has a built-in way to fill your survey with automated test responses before you
          field it. It&apos;s free, instant, and every researcher should run it at least once before
          launching. Here&apos;s how to do it, and what those responses can and can&apos;t tell you.
        </P>

        <H2>How to generate test responses in Qualtrics</H2>
        <ol className="list-decimal pl-6 space-y-2 mb-4 text-slate-700 leading-relaxed">
          <li>Open your survey project in Qualtrics.</li>
          <li>Click <strong>Tools</strong> in the survey editor toolbar.</li>
          <li>Select <strong>Review</strong>, then <strong>Generate test responses</strong>.</li>
          <li>Choose how many responses to generate and confirm.</li>
          <li>
            Open <strong>Data &amp; Analysis</strong> to inspect the generated data. When
            you&apos;re done, filter and delete the test responses (they&apos;re flagged as survey
            previews) before collecting real data.
          </li>
        </ol>
        <P>
          One important thing to know before you rely on the output: these test responses are{" "}
          <strong>random clicks</strong>, not simulated participants. That makes them great for some
          checks and useless for others.
        </P>

        <div className="overflow-hidden rounded-lg border border-slate-200 mb-6">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-slate-50 text-slate-600">
                <th className="text-left font-semibold px-4 py-2"></th>
                <th className="text-left font-semibold px-4 py-2">Qualtrics test responses</th>
                <th className="text-left font-semibold px-4 py-2">AI respondents</th>
              </tr>
            </thead>
            <tbody className="text-slate-700">
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">How answers are chosen</td>
                <td className="px-4 py-2">Random clicks</td>
                <td className="px-4 py-2">Questions are read and answered in persona</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Data pipeline &amp; variable check</td>
                <td className="px-4 py-2 text-green-700 font-semibold">Yes</td>
                <td className="px-4 py-2 text-green-700 font-semibold">Yes</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Detects a dead manipulation</td>
                <td className="px-4 py-2 text-slate-400">No (conditions answer identically)</td>
                <td className="px-4 py-2 text-green-700 font-semibold">Yes</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Flags confusing wording</td>
                <td className="px-4 py-2 text-slate-400">No</td>
                <td className="px-4 py-2 text-green-700 font-semibold">Yes</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Early effect-direction signal</td>
                <td className="px-4 py-2 text-slate-400">No (pure noise)</td>
                <td className="px-4 py-2 text-green-700 font-semibold">Yes</td>
              </tr>
              <tr className="border-t border-slate-100">
                <td className="px-4 py-2 font-medium">Cost</td>
                <td className="px-4 py-2">Free</td>
                <td className="px-4 py-2">A few dollars</td>
              </tr>
            </tbody>
          </table>
        </div>

        <H2>What the built-in generator is good for</H2>
        <P>
          Qualtrics test responses are <strong>random</strong>: the generator walks through your
          survey picking arbitrary answers. That makes it a solid plumbing check. Use it to
          confirm that:
        </P>
        <Ul>
          <li>Every question records data under the right variable name.</li>
          <li>Your dataset has the columns and format you expect before real data arrives.</li>
          <li>The survey can be completed end to end without a hard error.</li>
          <li>Randomized conditions are actually being assigned.</li>
        </Ul>

        <H2>What random responses can&apos;t tell you</H2>
        <P>
          Because the answers are random, they carry no signal. Random test data can&apos;t tell
          you whether:
        </P>
        <Ul>
          <li>
            <strong>Your manipulation does anything.</strong> Random respondents in condition A and
            condition B will answer identically, by construction. The most expensive survey failure
            (a manipulation that doesn&apos;t move anyone) is invisible.
          </li>
          <li>
            <strong>Your wording is confusing.</strong> A random clicker never gets confused. A
            double-barreled question, a reversed scale, or an ambiguous vignette sails through.
          </li>
          <li>
            <strong>Your skip logic makes sense.</strong> Random data exercises branches, but it
            can&apos;t notice that a branch stranded respondents somewhere that makes no sense for
            a human.
          </li>
          <li>
            <strong>Your effect has any signs of life.</strong> There is no direction or size in
            noise.
          </li>
        </Ul>

        <H2>The next step up: respondents that read the survey</H2>
        <P>
          AI respondents sit between random test data and a paid human pilot. They actually read
          each question (vignette, images, scales) and answer in character as personas with
          demographics, which means conditions can differ, confusing wording produces confused
          answers, and a manipulation that does nothing shows up as a flat result{" "}
          <em>before</em> you&apos;ve spent your participant budget. In our{" "}
          <Link
            href="/research"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            benchmark on 17 classic behavioral experiments
          </Link>
          , an ensemble of AI respondents reproduced about 91% of known human effects: far from
          perfect, but a dramatically stronger pretest signal than random clicks.
        </P>
        <div className="bg-blue-50 border border-blue-200 rounded-xl p-5 my-6">
          <p className="text-slate-800 leading-relaxed text-[15px]">
            <strong>Try it on your own survey:</strong> export your .qsf (Tools &rarr;
            Import/Export &rarr; Export Survey) and{" "}
            <Link href="/" className="text-blue-700 hover:text-blue-800 underline underline-offset-2 font-medium">
              upload it to Doppelganger
            </Link>{" "}
            (no API access needed, a free 3-respondent trial run, and your randomization and
            branching run exactly as designed).
          </p>
        </div>

        <H2>A sensible testing ladder</H2>
        <Ul>
          <li>
            <strong>1. Preview yourself</strong>: catch typos and obvious breakage.
          </li>
          <li>
            <strong>2. Qualtrics test responses</strong>: verify the data pipeline and variable
            names.
          </li>
          <li>
            <strong>3. AI respondents</strong>: check that the manipulation moves, the logic makes
            sense, and the effect shows signs of life.
          </li>
          <li>
            <strong>4. A small human pilot, then the real sample</strong>: the confirmatory steps
            that only people can provide.
          </li>
        </Ul>
        <P>
          Steps 1 and 2 are free inside Qualtrics. Step 3 is what Doppelganger does: point it at
          your Qualtrics survey and it runs AI respondents through your actual survey flow
          (randomizer, branching, and all) for a few dollars instead of a few hundred.
        </P>
      </>
    ),
  },
  {
    slug: "qualtrics-api-access-university",
    title: "How to get Qualtrics API access at a university (and what to tell your admin)",
    description:
      "A step-by-step guide to getting your Qualtrics API token on a university brand account, including a copy-paste request email for your Qualtrics administrator.",
    date: "2026-10-28",
    readMinutes: 4,
    Body: () => (
      <>
        <P>
          If you&apos;re a student or faculty member trying to use the Qualtrics API (for a
          pretesting tool, a data pipeline, or your own scripts), you&apos;ve probably hit this
          wall: you open <strong>Account Settings &rarr; Qualtrics IDs</strong> and the API section
          is missing, or there&apos;s no &ldquo;Generate Token&rdquo; button. That&apos;s not a bug.
          On university (&ldquo;brand&rdquo;) accounts, API access is a per-user permission that
          your Qualtrics brand administrator has to switch on. Here&apos;s how to get it.
        </P>
        <P>
          <em>
            Update: if you&apos;re here because of Doppelganger specifically, you no longer need
            API access at all: you can upload your survey&apos;s .qsf export directly and skip
            this entire process. The guide below still applies to the API connection mode and any
            other tool that needs a token.
          </em>
        </P>

        <H2>Step 1: Find your brand administrator</H2>
        <P>
          Every university Qualtrics license has one or more brand admins, usually in the
          library, central IT, or the research computing office. Search your university&apos;s site
          for &ldquo;Qualtrics support&rdquo; or ask your department&apos;s IT contact. This is the
          person who can enable the permission; Qualtrics itself can&apos;t do it for you.
        </P>

        <H2>Step 2: Send the request (copy-paste template)</H2>
        <P>Admins approve these routinely. Something like this is all it takes:</P>
        <div className="bg-slate-50 border border-slate-200 rounded-xl p-5 mb-4 text-[15px] text-slate-700 leading-relaxed">
          <p className="mb-2">Subject: Enable Qualtrics API access for my account</p>
          <p className="mb-2">Hi,</p>
          <p className="mb-2">
            Could you please enable the &ldquo;Access API&rdquo; permission for my Qualtrics user
            ([your university email])? I need it to run a survey pretesting tool against a survey I
            own. The tool only reads the survey I point it at and creates a working copy in my own
            account. It doesn&apos;t touch other users&apos; projects or any collected data.
          </p>
          <p>Thank you!</p>
        </div>
        <P>
          If your admin wants specifics about what a third-party tool does with the token, send
          them the tool&apos;s security documentation. For Doppelganger, that&apos;s our{" "}
          <Link
            href="/security"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            security page
          </Link>
          , which lists every API call we make and what is read versus written.
        </P>

        <H2>Step 3: Generate your token</H2>
        <P>
          Once the permission is on: profile icon &rarr; <strong>Account Settings</strong> &rarr;{" "}
          <strong>Qualtrics IDs</strong> &rarr; under <strong>API</strong>, click{" "}
          <strong>Generate Token</strong>. Copy the token somewhere safe. Treat it like a
          password, because it grants the same access your account has.
        </P>

        <H2>Good token hygiene</H2>
        <Ul>
          <li>
            <strong>Tokens are account-level.</strong> Qualtrics doesn&apos;t offer per-survey
            tokens, so only paste yours into tools you have a reason to trust, and read what they
            say they do with it.
          </li>
          <li>
            <strong>Regenerate after one-off uses.</strong> Clicking Generate Token again instantly
            invalidates the old token. If you used a tool for a single pretest, you can kill the
            credential the same afternoon.
          </li>
          <li>
            <strong>Never commit a token to code or share it in email.</strong> Anyone holding it
            is you, as far as Qualtrics is concerned.
          </li>
        </Ul>

        <H2>While you wait for your admin</H2>
        <P>
          Approval usually takes a day or two. It&apos;s a good moment to pretest everything else:
          preview the survey yourself, run Qualtrics&apos;s built-in test responses to check your
          data pipeline, and tighten wording, so that when the token arrives, you&apos;re ready to
          run.
        </P>
      </>
    ),
  },
  {
    slug: "what-are-synthetic-respondents",
    title: "What are synthetic respondents? An honest guide to AI survey participants",
    description:
      "Synthetic respondents, silicon sampling, digital twins: what these terms mean, what the evidence says AI participants can and can't do, and how to use them without fooling yourself.",
    date: "2026-10-22",
    readMinutes: 6,
    Body: () => (
      <>
        <P>
          <strong>Synthetic respondents</strong> are AI systems (today, large language models)
          that answer survey questions as if they were human participants. Instead of recruiting
          people, you prompt a model to adopt a persona (&ldquo;a 34-year-old nurse in Ohio&rdquo;)
          and run it through your questionnaire. The idea now goes by several names:
          &ldquo;silicon sampling,&rdquo; &ldquo;AI participants,&rdquo; &ldquo;digital
          twins,&rdquo; &ldquo;synthetic data.&rdquo; The hype is loud in both directions, so
          here&apos;s what the evidence actually supports.
        </P>

        <H2>The terms, untangled</H2>
        <Ul>
          <li>
            <strong>Synthetic respondents / AI participants</strong>: the umbrella term for LLMs answering
            surveys in character, usually conditioned on demographic personas.
          </li>
          <li>
            <strong>Silicon sampling</strong>: the academic term, coined by{" "}
            <Ext href="https://doi.org/10.1017/pan.2023.2">Argyle et al. (2023)</Ext>, for using
            persona-conditioned LLMs to approximate the response distributions of human
            subpopulations.
          </li>
          <li>
            <strong>Digital twins</strong>: a stronger claim, a model conditioned on a{" "}
            <em>specific real person&apos;s</em> past answers, meant to predict that individual.{" "}
            <Ext href="https://arxiv.org/abs/2505.17479">Twin-2K-500</Ext> (Toubia et al., 2025) is
            the landmark dataset here.
          </li>
        </Ul>

        <H2>What the evidence says they can do</H2>
        <P>
          The replication record is stronger than skeptics expect. On the Twin-2K-500 battery of 17
          classic heuristics-and-biases experiments, our ensemble of off-the-shelf models{" "}
          <Link
            href="/research"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            reproduced 15.5 of 17 known human effects (~91%)
          </Link>: framing, anchoring, conjunction fallacy, sunk cost, and more (see the{" "}
          <Link
            href="/biases"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            bias-by-bias breakdown
          </Link>
          ). Economists have found
          LLMs reproducing classic results as{" "}
          <Ext href="https://www.nber.org/papers/w31122">simulated economic agents</Ext> (Horton,
          2023). The pattern across studies: well-established, robust human effects usually
          re-emerge in AI respondents.
        </P>

        <H2>What they reliably get wrong</H2>
        <Ul>
          <li>
            <strong>They can be too rational.</strong> Effects that depend on people missing
            something (like a masked dominant option) often fail to reproduce: the model spots the
            trick.
          </li>
          <li>
            <strong>Variance is too small.</strong> AI respondents tend to agree with each other
            more than humans do, which inflates apparent power and shrinks realistic noise.
          </li>
          <li>
            <strong>Individual-level prediction is hard.</strong> Even twins conditioned on a
            person&apos;s own past answers reproduce only about half of expected effects. Predicting{" "}
            <em>a specific person</em> is a much harder problem than reproducing{" "}
            <em>population-level effects</em>.
          </li>
          <li>
            <strong>Novel or culture-bound effects are uncertain.</strong> The benchmark record is
            built on classic paradigms; an effect unlike anything in the literature is exactly where
            an AI result deserves the least trust.
          </li>
        </Ul>

        <H2>The honest use case: pretesting, not replacing</H2>
        <P>
          Used as a <em>replacement</em> for human data, synthetic respondents will eventually burn
          you: a hit isn&apos;t proof and a null isn&apos;t a verdict. Used as a{" "}
          <em>pretest</em>, they&apos;re the best new tool in years: for a few dollars you learn
          whether your manipulation moves anything, whether your logic and wording survive contact
          with a reader, and whether your effect shows signs of life, before you spend hundreds on
          participants. Field the studies that pass; fix or rethink the ones that don&apos;t.
        </P>
        <P>
          That&apos;s the philosophy Doppelganger is built on: run your actual Qualtrics survey
          through AI respondents first, then spend your participant budget where it counts. If
          you&apos;re evaluating the category, we also wrote an{" "}
          <Link
            href="/blog/synthetic-respondent-tools"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            honest comparison of the major synthetic respondent tools
          </Link>
          , including where each one (us included) shouldn&apos;t be trusted.
        </P>
      </>
    ),
  },
  {
    slug: "what-does-a-survey-study-cost",
    title: "What a behavioral study really costs, and where the money gets wasted",
    description:
      "A realistic budget for fielding a survey experiment on Prolific or MTurk in 2026, the hidden multipliers researchers forget, and the cheapest ways to stop paying for broken studies.",
    date: "2026-10-15",
    readMinutes: 5,
    Body: () => (
      <>
        <P>
          Every researcher eventually does this math on a napkin, so let&apos;s do it properly. The
          headline: a single well-powered, two-condition online experiment routinely costs{" "}
          <strong>several hundred to a few thousand dollars</strong>, and the most common way to
          waste that money has nothing to do with the platform you choose.
        </P>

        <H2>The core arithmetic</H2>
        <P>
          Participant cost is <em>(minutes &times; hourly rate &times; N) + platform fees</em>. A
          worked example: a 10-minute study paying a fair $12/hour is $2 per participant. Power a
          medium effect (d &asymp; 0.5) at 80% in a two-group design and you need roughly 64 per
          condition: call it 130 people with a little buffer. That&apos;s $260 in payments, plus
          platform fees (typically 25&ndash;40% on top across Prolific, MTurk with a requester fee,
          or CloudResearch): roughly <strong>$325&ndash;$365 all-in</strong>.
        </P>
        <P>
          Now the sobering version: halve the effect size (d &asymp; 0.25, common for subtle
          manipulations) and you need ~250 per condition. The same study is now{" "}
          <strong>$1,250&ndash;$1,400</strong>. Add a third condition, a longer instrument, or a
          specialized sample (parents, clinicians, a specific nationality) and multi-thousand-dollar
          studies arrive fast.
        </P>

        <H2>The hidden multipliers</H2>
        <Ul>
          <li>
            <strong>Exclusions.</strong> Attention-check failures, speeders, and duplicate IPs
            commonly eat 5&ndash;15% of a sample. You pay for those responses anyway.
          </li>
          <li>
            <strong>Re-fielding.</strong> The silent budget killer. A broken branch, a reversed
            scale, or a manipulation that didn&apos;t land, and the whole run is dead. Nobody budgets
            for running the study twice, yet it happens constantly.
          </li>
          <li>
            <strong>Pilots.</strong> A proper human pilot of 30&ndash;50 people is another
            $75&ndash;$150 per iteration, and wording usually takes more than one iteration.
          </li>
        </Ul>

        <H2>Where the waste actually is</H2>
        <P>
          Platform fees get the grumbling, but the real waste is <strong>paying full price to
          discover your study was broken</strong>. Every dollar spent collecting data from a survey
          with a dead manipulation or corrupted skip logic is a dollar that bought you nothing but
          the bad news. The cheapest money you will ever spend on a study is whatever it costs to
          find those problems <em>before</em> N = 500 sees it.
        </P>

        <H2>The cheap insurance stack</H2>
        <Ul>
          <li>
            <strong>Free:</strong> preview the survey yourself; run Qualtrics&apos;s built-in test
            responses to verify the data pipeline.
          </li>
          <li>
            <strong>A few dollars:</strong> run AI respondents through the real survey (actual
            randomizer, actual branching) to check the manipulation moves, the wording survives a
            reader, and the effect shows signs of life. (This is what Doppelganger does.)
          </li>
          <li>
            <strong>A hundred dollars:</strong> a small human pilot for the things only people can
            tell you: timing, fatigue, open-text quality.
          </li>
          <li>
            <strong>The real spend:</strong> field the full sample once, on a study you already
            know works.
          </li>
        </Ul>
        <P>
          For the sample-size math behind these numbers, see our{" "}
          <Link
            href="/blog/how-many-participants-do-i-need"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            power-analysis primer
          </Link>, or plug your own study into the free{" "}
          <Link
            href="/sample-size-calculator"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            sample size &amp; cost calculator
          </Link>
          .
        </P>
      </>
    ),
  },
  {
    slug: "can-ai-replace-survey-respondents",
    title: "Can AI replace survey respondents? What the evidence says",
    description:
      "We benchmarked AI respondents against a published dataset of 17 classic behavioral experiments. Here's what replicated, what didn't, and how to use AI pretesting honestly.",
    date: "2026-08-09",
    readMinutes: 5,
    Body: () => (
      <>
        <P>
          Survey research is expensive. A single well-powered study on Prolific or MTurk can run
          into the hundreds or thousands of dollars, and if your manipulation doesn&apos;t land or
          your wording confuses people, you often find out only <em>after</em> you&apos;ve paid.
          That&apos;s the problem AI &ldquo;respondents&rdquo; promise to solve: run your study on
          simulated participants first, cheaply, and catch the duds before you field them on humans.
        </P>
        <P>But do AI respondents actually behave like people? We put it to a real test.</P>

        <H2>The benchmark</H2>
        <P>
          We used{" "}
          <Ext href="https://arxiv.org/abs/2505.17479">Twin-2K-500</Ext> (Toubia et al., 2025), a
          published dataset built on the answers of more than 2,000 real people to 17 classic
          heuristics-and-biases experiments: framing effects, the Linda conjunction problem,
          anchoring, sunk-cost, and more. We ran all 17 studies through an ensemble of AI
          respondents (several models, counting an effect as reproduced when any of them shows it)
          and tallied how many of these well-established human effects it reproduced.
        </P>

        <H2>The result</H2>
        <P>
          Our ensemble reproduced <strong>15.5 of the 17 effects (about 91%)</strong>. For
          comparison, the AI &ldquo;digital twins&rdquo; built in the original study (models
          conditioned on each real person&apos;s prior answers) reproduced 9. On the same studies,
          scored the same way, our respondents matched <em>far more</em> of the known human effects.
          (The half-point is the endowment effect, which reproduces only partially.)
        </P>
        <P>
          The practical read: <strong>if your effect is real, there&apos;s roughly a 90% chance
          it will show up in AI respondents too.</strong> That makes an AI pretest a strong early
          signal about whether an idea is worth fielding.
        </P>

        <H2>What it does <em>not</em> mean</H2>
        <P>We think the honest framing matters more than the headline, so here are the limits:</P>
        <Ul>
          <li>
            <strong>It is not a replacement for human data.</strong> Even across the ensemble, one
            of the 17 effects (dominance neglect) didn&apos;t reproduce and one more (the endowment
            effect) only partially. AI respondents can still be too rational and miss some biases.
            Any single model reproduces fewer effects than the ensemble does.
          </li>
          <li>
            <strong>A null isn&apos;t a death sentence, and a hit isn&apos;t proof.</strong> Use the
            pretest to prioritize and de-risk, not to make the final call.
          </li>
          <li>
            <strong>Text and images, for now.</strong> Our respondents read written questions and
            see image stimuli; they can&apos;t yet watch video or listen to audio.
          </li>
        </Ul>

        <H2>How to use it</H2>
        <P>
          Treat an AI pretest the way you&apos;d treat a pilot: a cheap first look. Run your survey
          through AI respondents to catch broken skip logic, dead-on-arrival manipulations, and
          confusing wording, then spend your participant budget on the studies that already show
          signs of life. That&apos;s the whole idea behind Doppelganger.
        </P>
        <P>
          For the full methodology, per-experiment results, and honest limitations, see our{" "}
          <Link
            href="/research"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            technical report
          </Link>
          .
        </P>
      </>
    ),
  },
  {
    slug: "how-to-pretest-a-survey",
    title: "How to pretest a survey before you pay for participants",
    description:
      "A practical checklist for catching broken logic, dead manipulations, and confusing wording before you spend your participant budget.",
    date: "2026-08-07",
    readMinutes: 4,
    Body: () => (
      <>
        <P>
          Most wasted participant budget goes not to bad ideas but to good
          ideas that were fielded before the survey itself was ready. A pretest is the cheapest
          insurance you can buy. Here&apos;s what to check before a single real participant sees your
          study.
        </P>

        <H2>1. Walk every branch</H2>
        <P>
          Skip logic and randomized conditions are where surveys quietly break. Confirm that every
          arm routes correctly, that no one gets stranded, and that embedded data carries through to
          the end. Bugs here silently corrupt your data rather than throwing an error.
        </P>

        <H2>2. Check that your manipulation actually moves something</H2>
        <P>
          The most expensive failure is a manipulation that reads clearly to you but does nothing to
          respondents. Look at whether your conditions produce a difference on the manipulation check
          <em>before</em> you care about the outcome. If the manipulation doesn&apos;t move, nothing
          downstream will.
        </P>

        <H2>3. Read your wording like a stranger</H2>
        <Ul>
          <li>Double-barreled questions (&ldquo;how clear and useful was this?&rdquo;).</li>
          <li>Leading or loaded phrasing that telegraphs the &ldquo;right&rdquo; answer.</li>
          <li>Scales with missing or overlapping options.</li>
          <li>Jargon that means something to you but not to your sample.</li>
        </Ul>

        <H2>4. Estimate the effect, not just the plumbing</H2>
        <P>
          A pretest can also give you a rough sense of direction and size, enough to decide whether
          the effect is worth powering for. AI respondents are useful here: if a real effect shows up
          in a cheap simulated run, that&apos;s a green light to invest in a proper sample.
        </P>

        <H2>5. Then field with confidence</H2>
        <P>
          Once the logic is clean, the manipulation moves, and the wording is tight, you can spend on
          human participants knowing you&apos;re paying to measure an effect, not to debug a survey.
        </P>
      </>
    ),
  },
  {
    slug: "how-many-participants-do-i-need",
    title: "How many participants do I need? A quick power-analysis primer",
    description:
      "A plain-English guide to sample size and statistical power for behavioral studies, and how to avoid the underpowered pilot trap.",
    date: "2026-08-05",
    readMinutes: 6,
    Body: () => (
      <>
        <P>
          &ldquo;How many participants do I need?&rdquo; is the most common question in study design,
          and the honest answer is: it depends on how big your effect is and how sure you want to be
          that you&apos;ll detect it. Here&apos;s the plain-English version.
        </P>

        <H2>The three levers</H2>
        <Ul>
          <li>
            <strong>Effect size</strong>: how big the difference you&apos;re looking for is. Smaller
            effects need bigger samples. This is the lever people underestimate most.
          </li>
          <li>
            <strong>Power</strong>: your chance of detecting a real effect. Convention is 80%, but
            90% is safer for effects you can&apos;t easily re-run.
          </li>
          <li>
            <strong>Alpha</strong>: your tolerance for a false positive, usually 5%.
          </li>
        </Ul>

        <H2>Rough rules of thumb</H2>
        <P>
          For a simple two-group comparison at 80% power and a medium effect (d ≈ 0.5), you need
          roughly 64 people per condition. Halve the effect (d ≈ 0.25) and that jumps to about 250
          per condition. The takeaway: small effects are expensive, and guessing your effect size is
          the biggest source of underpowered studies.
        </P>

        <H2>Avoid the underpowered-pilot trap</H2>
        <P>
          A common mistake is running a tiny pilot, seeing a &ldquo;promising&rdquo; result, and
          scaling up, even though the pilot was too small to mean anything. Pilots are great for checking
          that a study <em>works</em>; they&apos;re unreliable for estimating how big an effect is.
        </P>

        <H2>Where AI pretesting fits</H2>
        <P>
          You can&apos;t derive your final sample size from AI respondents, but you can use a cheap
          AI pretest to sanity-check direction and catch a manipulation that does nothing before you
          commit to a power analysis at all. Try our free{" "}
          <Link
            href="/sample-size-calculator"
            className="text-blue-700 hover:text-blue-800 underline underline-offset-2"
          >
            sample size calculator
          </Link>{" "}
          for the common two-condition case (with a fielding-cost estimate), use{" "}
          <Ext href="https://www.gpower.hhu.de/">G*Power</Ext> for complex designs, and use a
          pretest to make sure the thing you&apos;re powering for is actually there.
        </P>
      </>
    ),
  },
];

export function getPost(slug: string): Post | undefined {
  return POSTS.find((p) => p.slug === slug);
}
