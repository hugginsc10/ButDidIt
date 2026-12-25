// Shared by the finished challenge and the release gate. These are plain links. Nothing is submitted.
import {IconArrowRight, IconLock} from "@tabler/icons-react";
import {repository} from "./links.js";

const proposal = repository + "/issues/new?template=synthetic-case.yml";
const privateGuide = repository + "/blob/main/SECURITY.md#report-a-problem-privately";

export function Invite() {
  return <section className="invite" aria-labelledby="invite-title">
    <h2 id="invite-title">Challenge ButDidIt</h2>
    <p>Build a small, made-up search or write and see if the checker gets it right. Where to send it depends on what you find.</p>
    <div className="invite-paths">
      <div className="invite-private">
        <h3><IconLock size={20} aria-hidden/>Suspected false PERMIT</h3>
        <p>It permitted something the evidence doesn’t support. Don’t post any details, even if your example is made up. The instructions explain how to ask for a private contact.</p>
        <a className="text-link" href={privateGuide}>Read the private reporting instructions <IconArrowRight size={18} aria-hidden/></a>
      </div>
      <div>
        <h3>A case worth testing</h3>
        <p>It refused a valid result, or its tests miss a situation. Share what you expected, what happened and a similar case that should pass.</p>
        <a className="text-link" href={proposal}>Propose a synthetic case <IconArrowRight size={18} aria-hidden/></a>
      </div>
    </div>
    <p className="invite-note">Both links open GitHub. You need an account to post there. Proposals are public, and you choose whether to be credited. Not every case will be added. Never include real data, receipts or logs. This page sends nothing.</p>
  </section>;
}
