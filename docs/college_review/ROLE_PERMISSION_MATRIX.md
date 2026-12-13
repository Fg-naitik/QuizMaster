# User Role and Permission Matrix

| Capability | Admin | Teacher | Student |
| --- | :---: | :---: | :---: |
| Manage academic hierarchy and user accounts | Yes | No | No |
| Create/edit owned or shared examinations | Yes | Yes, scoped | No |
| Take assigned/available examinations | No | No | Yes, own attempts |
| View examination answers | Authorized oversight | Owned/shared quizzes | Own attempt only |
| Manage feedback/question issues | Institution oversight | Related quizzes | Submit/view own |
| Institution analytics and exports | Yes | No | No |
| Class/quiz analytics and reports | No | Authorized classes/quizzes | No |
| Personal performance | No | No | Yes, published results only |
| Quality & Reliability, risks, corrective actions | Yes | No | No |

Hidden controls are not relied upon: route decorators and service queries enforce these boundaries.
