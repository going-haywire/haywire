# Questionnaire

The Questionnaire an agent posted for a live check. Answer it, then submit.

Shows the Questionnaire an agent posted, so the user can work through it and submit.

An agent posts it with the `post_questionnaire` tool and reads the answers
back with `get_findings`. Answering needs the edit tier; a viewer sees the
form read-only. After *Submit* the form is read-only for everyone.

When an agent posts, the aside opens on this tab in every studio window.
The questionnaire leaves the studio once the agent has read the submitted
answers, or when you press *Discard*.

## Reference

- Key: `haybale-studio:editor:QuestionnaireEditor` · kind: editor · class: `QuestionnaireEditor`
- default_slot: `aside`
- opens: `OpenBehavior.REQUIRED`
- order: `100`
