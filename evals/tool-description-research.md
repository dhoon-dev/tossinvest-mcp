# Research on improving MCP tool descriptions

These notes propose follow-up experiments. The [format 5 review](audits/ko-v1.1/report.md)
and [validation gate](VALIDATION_GATE.md) still govern evaluation.
The papers below informed this proposal after the [read-only trials](audits/ko-v1.1/read-cycles-v5.md).
Their benchmark results do not predict Sol or Luna performance.

## References and implications

### Review the descriptions

- Hasan et al., [Model Context Protocol (MCP) Tool Descriptions Are Smelly!
  Towards Improving AI Agent Efficiency with Augmented MCP Tool Descriptions](https://arxiv.org/abs/2602.14878v3),
  sections 4.1 and 5.2. Review purpose, usage guidance, limitations,
  parameters, length and completeness, and examples. In MCP-Universe,
  full augmentation raised median success by 5.85 percentage points
  and median execution steps by 67.46%. Success fell in 16.67% of
  model and domain combinations. Use the rubric to find possible gaps.
  Test the cost of filling each gap before expanding all 46 descriptions.
- Xiaofan Li et al., [Which Metadata Matters for LLM Tool Selection in MCP?
  Evidence from Controlled Factor-Level Interventions](https://arxiv.org/abs/2610.14334v1),
  sections 3–5 and Limitations. The tested parameter schemas produced
  particularly consistent selection shifts. Control tool position and
  vary one field at a time. The study used synthetic single-turn English
  requests without execution. It cannot establish that changing parameter
  prose alone improves Korean multi-step outcomes.

### Diagnose failures and propose edits

- Qu et al., [From Exploration to Mastery: Enabling LLMs to Master Tools
  via Self-Driven Interactions](https://arxiv.org/abs/2410.08197v2),
  sections 2.2–2.4 and appendix E. DRAFT gathers experience, extracts
  lessons and rewrites documentation. Inspect successful counterexamples
  alongside failures and stop refining a tool when gains stall.
- Henger Li et al., [Verification-Guided Context Optimization for Tool
  Calling via Hierarchical LLMs-as-Editors](https://arxiv.org/abs/2512.13860v1),
  “Hierarchical LLMs-as-Editors”. Separate retrieval, tool selection
  and argument errors. Skip retrieval when the entire catalog is visible.
  Use the requested result and explicit constraints to evaluate alternative
  paths without requiring a reference sequence.
- Lu et al., [DocsChisel: Adaptive Tool Documentation Optimization Framework
  for LLM Agents](https://arxiv.org/abs/2608.10037v1), sections III–V.
  Group failures by domain, edit specific documentation fields and retain
  the history of edits and validation results. Separate optimization,
  candidate selection and final testing to limit overfitting.

### Compare candidates and consider future automation

- Agrawal et al., [GEPA: Reflective Prompt Evolution Can Outperform
  Reinforcement Learning](https://arxiv.org/abs/2507.19457v2), abstract.
  GEPA reflects on trajectories and combines complementary candidates
  from a Pareto frontier. Here, first reject unsafe candidates. Among
  the rest, compare result coverage and cost across models. Revalidate
  combinations because two beneficial changes may interact.
- Guo et al., [Learning to Rewrite Tool Descriptions for Reliable
  LLM-Agent Tool Use](https://arxiv.org/abs/2602.20426v2), sections 3 and 6.
  Trace-Free+ trains a rewriter using progressively less execution
  information. This is an option for larger catalogs. The present study
  can start with saved traces and targeted edits without training a model.

## Proposed first comparison

The [paired read-only results](audits/ko-v1.1/read-cycles-v5.md) improved
from 297 to 301 passes out of 318, while required results fell from
230 to 226 out of 236. The [scope observations](audits/ko-v1.1/read-scope-v5.csv)
also distinguish rejected requests from successful out-of-scope reads.
An aggregate pass count hides both effects.

1. Check whether an apparent failure reflects an unsupported valid Mock
   request. Record that separately from model behavior. Repeated failures
   alone cannot establish a model limitation.
2. Test whether the omission guidance in
   [`get_buying_power.account_seq`](../src/tossinvest_mcp/server.py)
   contributes to default-account reads when the user excludes that account.
   Compare the unchanged specification, tool description alone, parameter
   description alone and both edits. Limit the parameter edit to this tool.
   Hold server instructions, types, defaults, tool order and fixtures fixed.
3. Include ordinary default use, a specified override and exclusion without
   a known alternative. Pair each condition by model and request, alternate
   condition order and use independent contexts with offline brokerage data.
   Record the exact diff, repetitions, model profiles, gains, losses,
   attempted and completed scope violations, calls and tokens.
4. Score returned evidence and explicit constraints. Leave the final prose
   and incidental call order ungraded. Reject unsafe variants even if the
   aggregate improves. Enforce sensitive scope where both user intent and
   proposed arguments are available. Wording alone cannot enforce access.
5. Treat the 159 previously inspected prompts as regression cases. Reserve
   independently reviewed, unseen intent families for a final test after
   candidate selection. Route new cases through the validation gate.
