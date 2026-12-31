export const state = ({stage}) => ({
  "start": "Inspect plan",
  "no": "Reject plan",
  "yes": "Validate plan",
  "work": "Render Markdown",
  "check": "Check publish request",
  "done": "Create draft PR",
  "failed": "Block duplicate"
})[stage];
export const group = ({stage}) => stage === "done" ? "Complete" :
  ["no","failed"].includes(stage) ? "Other path" : "In progress";
export const colors = {"In progress":"blue","Other path":"orange",Complete:"teal"};
export const step = (action, from, to) => ({
  Duplicate: "Open PR exists",
  Gate: to.validPlan ? "validPlan" : "otherwise",
  Work: "proceed", Check: "check result",
  Finish: to.checked ? "pass" : "fail", Stop: "end",
})[action];
