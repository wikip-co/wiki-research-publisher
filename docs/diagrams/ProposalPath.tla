---------------------- MODULE ProposalPath ----------------------
VARIABLES stage, validPlan, checked
vars == <<stage, validPlan, checked>>
Init == /\ stage = "start" /\ validPlan \in BOOLEAN /\ checked = FALSE
Gate == /\ stage = "start"
        /\ stage' = IF validPlan THEN "yes" ELSE "no"
        /\ UNCHANGED <<validPlan, checked>>
Work == /\ stage = "yes" /\ stage' = "work"
        /\ UNCHANGED <<validPlan, checked>>
Check == /\ stage = "work" /\ stage' = "check"
         /\ checked' \in BOOLEAN /\ UNCHANGED validPlan
Finish == /\ stage = "check"
          /\ stage' = IF checked THEN "done" ELSE "failed"
          /\ UNCHANGED <<validPlan, checked>>
Stop == /\ stage \in {"done", "no", "failed"} /\ UNCHANGED vars
Duplicate == /\ stage = "check" /\ stage' = "failed"
        /\ checked' = FALSE /\ UNCHANGED validPlan
Next == Duplicate \/ Gate \/ Work \/ Check \/ Finish \/ Stop
Prerequisite == stage \in {"yes", "work", "check", "done"} => validPlan
Completion == stage = "done" => (validPlan /\ checked)
NoFalseSuccess == stage = "failed" => ~checked
========================================================================
