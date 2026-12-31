# Validate a plan and inspect its patch

Start with validate-plan and inspect the packet, plan and destination together.

[[src/wiki_research_publisher/validate.py]] checks the proposed structure. [[src/wiki_research_publisher/pipeline.py#run_draft]] prepares the draft and [[src/wiki_research_publisher/render.py]] renders the page changes.

Review exact ingredients, population, scope, citation markers, subsections and the surrounding existing text. Compare the base revision again before publication. A plan passing schema checks may still overstate the source.

## Troubleshooting and verification

Inspect [[src/wiki_research_publisher/git_pr.py#find_open_pr_duplicate]] before retrying a request with an uncertain outcome.

If a matching PR exists, compare its diff and destination. A network failure after submission may leave an open PR.

[[src/wiki_research_publisher/pipeline.py#run_publish]] crosses the publication boundary. Require explicit authority before invoking it. Verify the draft PR, merge and rendered page independently. Review edits in [[src/wiki_research_publisher/revise.py]] before considering a reusable rule.

See [[diagrams|the system views]] and [[lat|the component overview]].
