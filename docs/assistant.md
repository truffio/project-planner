# Working on a plan with an AI assistant

Any AI assistant that can use MCP servers can work on your plan. It reads the plan, answers
questions about it, and changes it through the planner's tools. You watch the result in the
viewer (`planner view <folder>`). This page is what the viewer's Work with AI page points to.

## Set it up once

Open the plan in the viewer, click **Work with AI** and copy the setup line. Run it in the plan
folder. It looks like this:

```
claude mcp add planner -- planner mcp
```

If you start the planner with `planner.bat`, the page shows the full path of the planner in place
of the second `planner`, because Windows does not find the word alone in a plan folder.

This is for Claude Code. `planner mcp` is the command that connects an assistant to the plan in
the current folder. It uses the planner service of that folder, or starts one in the background.
It stops when the assistant closes it.

## Another assistant

Add an MCP server in the assistant's settings, with the same command:

- Command: `planner`, or the full path shown on the Work with AI page
- Arguments: `mcp`
- Working folder: the plan folder (or give the folder as a last argument: `planner mcp <folder>`)

If the assistant can only connect to a web address, use the planner service directly. Start it
with `planner view <folder> --no-browser`. It writes `<folder>/.planner/service.json` with its
address and a token. The MCP endpoint is the address plus `/mcp`. Send the token as
`Authorization: Bearer <token>`. The token is private: do not share it.

## What you can say

- "Here's the brief for the office move. Build me a first WBS."
- "Permits take 3 weeks, not 6."
- "Put Marie on design at 50%."
- "Why does it end in June?"
- "Who is overloaded in April?"
- "Tag the safety requirements 'Regulatory'."

## How it works

- Changes are saved straight to the plan files. The viewer shows them as soon as they are saved.
- A value you state is recorded as yours. A value the assistant works out itself is recorded as
  proposed and shown in italics. A value taken from a document keeps that document as its source.
- Say "keep those" to accept proposed values: they become confirmed. The assistant never
  confirms on its own.
- Before removing something other items depend on, the assistant asks you.
- If the planner refuses a change, nothing is saved, and the assistant tells you why.
- There is no undo yet. To reverse a change, ask for the opposite change.
