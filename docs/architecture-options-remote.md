# Using the planner from anywhere: options

**Status:** proposal, 2026-12-27. Nothing is built or decided yet.

**What is asked:** run the planner on the owner's VPS and use it from an iPad or any other device. One user for now, so no accounts or sign-in in the planner. It must be possible to open it to several users later.

## In short

- **Recommended: option A, a private network.** The planner runs on the VPS, and only your own devices can reach it. There is no login to build, and the planner is not on the public internet.
- **Do not put it on a public address without any protection.** Anyone who finds the address could read and change your plans. "No login" is safe only if strangers cannot reach the page at all.
- **The planner needs a few changes first**, whichever option you choose. Today it accepts changes only from the computer it runs on.
- **Later users:** option A can carry a few people you know. Real accounts (option C) are worth building only when people outside your circle need it.

## The options

### A. Private network (recommended)

You install Tailscale on the VPS, the iPad and your computers. They form a private network. The planner gets a private address, such as `https://planner.your-network.ts.net`, that opens only on those devices.

- **For you:** install the Tailscale app on each device and sign in once. After that, you open a bookmark.
- **Good:** no login in the planner; nothing open to the internet; the planner keeps listening only inside the VPS, as today.
- **Less good:** it does not work on a device where you cannot install Tailscale, such as a borrowed computer.
- **Cost:** the free plan covers up to 6 users, but only for non-commercial use. For business use, take a paid plan, or run WireGuard yourself (free, more to set up).
- **Work in the planner:** small.

### B. Public address with a guard in front

The planner has an ordinary web address. A separate service, such as Cloudflare Access, stands in front. It emails you a code, and only the email addresses you listed get in.

- **For you:** any browser on any device, nothing to install. You enter a code from time to time.
- **Good:** works everywhere; to add a person, you add an email address.
- **Less good:** you need a domain name; your plans pass through Cloudflare; a wrong setting in the guard exposes everything.
- **Cost:** the domain. Cloudflare's free plan is for fewer than 50 users.
- **Work in the planner:** small, plus more care in the setup.

### C. Accounts in the planner itself

The planner gets its own sign-in, users, and rights per plan.

- **Good:** the real product for several users, with no outside service.
- **Less good:** by far the most work, and we become responsible for passwords, sessions and security fixes. Too much for one user.
- **Work in the planner:** large.

### Trying it without the VPS

Option A also works with the planner on your own PC instead of the VPS. The PC must stay on. It is a cheap way to find out how the planner feels on the iPad before moving anything.

## Side by side

| | A. Private network | B. Guarded public address | C. Accounts in the planner |
|---|---|---|---|
| Works on your iPad | Yes, with the Tailscale app | Yes, in the browser | Yes, in the browser |
| Works on a borrowed device | No | Yes | Yes |
| Reachable by strangers | No | Only the guard's sign-in page | The planner's sign-in page |
| Work in the planner | Small | Small | Large |
| Outside service | Tailscale | Cloudflare, and a domain | None |
| Several users | Up to 6 on the free plan | Fewer than 50 on the free plan | No outside limit |

## Talking to the assistant from the iPad

Seeing the plan is one half. The other is asking the assistant to change it.

| Way | How it works | Fits | Remarks |
|---|---|---|---|
| **1. Claude Code on the VPS** (recommended) | It runs beside the planner. You talk to it from the Claude app on the iPad ("Remote Control"). | A, B, C | Uses the assistant connection we already have. Nothing opens to the internet. Needs a paid Claude plan, not an API key. Must be kept running and restarted if it stops. |
| **2. The planner as a connector in Claude** | You talk in an ordinary Claude chat, and Claude calls the planner. | B, C; A with one public door | Claude connects from Anthropic's servers, so the planner's assistant address must be public, protected by a secret key. |

Start with way 1. Way 2 suits "any Claude session, anywhere", including sessions that run in the cloud, but it opens a door to the internet. It can be added later without redoing the rest.

## What must change in the planner

**Tried on 2026-12-27**, by sending requests the way options A and B would: the page opens, but every change is refused (`403`), and so is the assistant (`421`). Items 1 to 4 are needed before the first real use.

1. **Know its own address.** A setting for the address the planner is reached at, so it accepts changes from that page and still refuses other websites.
2. **Keep to one plans folder.** Today the page can open or create a plan in any folder its account can reach. On a server it should list and create plans in one folder only. The Browse button cannot work there, because it opens a window on the server.
3. **Backups.** There is no undo. The VPS needs an automatic daily copy of the plans, kept somewhere else, and a tested way to restore one.
4. **Start and update by itself.** One setup script: install, start with the server, restart after a failure, update with one command. The automatic tests already run on Linux.
5. **Touch.** The viewer was made for a mouse.
   - Safari on the iPad does not report a long press as a right-click, so the row menu (**Change to**) needs a button.
   - Double-tap to edit, and dragging on the sprint board, must be tried on a real iPad.
   - A trackpad or mouse connected to the iPad should avoid most of this.
6. **Work with AI page.** Its setup line would show the server's folder and program, which is wrong on another computer.
7. **A lasting key for the assistant**, only for way 2 or for assistants on other computers. Today the key changes at every start.

**One home for each plan.** Once a plan is on the VPS, that copy is the real one. Do not keep changing another copy on the PC: nothing merges them.

## Making room for several users

One thing matters early: **the planner shows one plan at a time, to everybody.** If you open another plan on the iPad, the page on your PC switches too. That is acceptable for one person and wrong for two.

| Step | Who | What it takes |
|---|---|---|
| 1 | You | Option A and items 1 to 6. |
| 2 | A few people you know | Each page keeps its own open plan. Changes show who made them: Tailscale and Cloudflare can both tell the planner who is asking. |
| 3 | A team or customers | Rights per plan (view or change), then option C or a sign-in service. |

To keep step 2 cheap, step 1 should follow two rules: the address of the page names the plan it shows, and every change records a user name, even while there is only one.

## Proposed first step

1. Try option A with the planner on your PC and your iPad, after item 1.
2. Note what is awkward by touch, and fix the worst.
3. Do items 2 to 4, then move to the VPS.
4. Add Claude Code on the VPS and talk to it from the iPad.

## Questions for the owner

1. Can you install Tailscale on every device you want to use? If not, choose B.
2. Is this for business use? That decides whether the free Tailscale plan is allowed.
3. Which VPS do you have: provider, system (for example Ubuntu 24.04) and memory? Does it already run other things?
4. Is talking to the assistant through the Claude app enough, or must it also work in ordinary Claude chats?

## Not verified

- Nothing has been tried on a real iPad or a VPS.
- How much memory the planner needs on a server has not been measured.
- Way 2 inside the Claude app on the iPad: Claude's help pages suggest it works, but do not say so clearly.
- Prices and limits are as published in 2026; check them before choosing.

## Sources

- Tailscale: [Serve](https://tailscale.com/docs/features/tailscale-serve), [pricing change of April 2026](https://tailscale.com/blog/pricing-v4), [free plans](https://tailscale.com/docs/account/manage-plans/free-plans-discounts.md)
- Cloudflare: [Access](https://www.cloudflare.com/en-gb/sase/products/access/), [one-time PIN](https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/one-time-pin/)
- Claude: [Remote Control](https://code.claude.com/docs/en/remote-control), [custom connectors](https://support.claude.com/en/articles/11175166), [connector keys](https://claude.com/docs/connectors/custom/add-unlisted)
- Safari on iPad: [WebKit bug 213953](https://bugs.webkit.org/show_bug.cgi?id=213953), [WebKit bug 202143](https://bugs.webkit.org/show_bug.cgi?id=202143)
