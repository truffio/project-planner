// What the Work with AI page tells the owner to type. docs/assistant.md carries the same line
// (a test compares them); `planner mcp` is the stdio bridge an assistant starts (D66). The service says
// how to start it on this computer: with the full path when the word `planner` is not found (#402).
export const setupLine = (mcpCommand: string): string => `claude mcp add planner -- ${mcpCommand}`
export const SETUP_COMMAND = setupLine('planner mcp')

export const EXAMPLES: string[] = [
  'Here’s the brief for the office move. Build me a first WBS.',
  'Permits take 3 weeks, not 6.',
  'Put Marie on design at 50%.',
  'Why does it end in June?',
  'Who is overloaded in April?',
  'Tag the safety requirements ‘Regulatory’.',
]
