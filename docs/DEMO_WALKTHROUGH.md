# Demonstration walkthrough

## A. Local profiles, no Moodle yet

1. Start the API and the frontend as in the README.
2. Open http://localhost:5173.
3. Enter as Amira Shah. Confirm the banner says this is a local demonstration session.
4. Open the Learning Atlas for DA101. The list and the map show the same activities. Edges exist only where a prerequisite was stored.
5. Open Learning Intelligence. Read a metric definition. The caution text stays on screen.
6. Open Assessment Lab, choose **Graded assessment: reading a result**, and read the question sentence. It quotes the incorrect count from stored attempts.
7. Open Activity Stream. Historical statements are `not sent` unless the worker has forwarded a pending one.
8. Sign out by loading `/enter` in a private window is not required: use a new session as Imani Abebe.
9. Continue the graded assessment, answer, and submit. The score is in the result region. Grade sync is pending or a permanent failure until a Moodle line item exists. It is not labelled verified.
10. As Amira, confirm Imani's attempt is not visible when you are signed in as another learner.

## B. With Moodle and the LRS

1. Follow [MOODLE_INTEGRATION.md](MOODLE_INTEGRATION.md) until `configure.php` prints a client id and deployment id.
2. Confirm Integration Hub lists Northstar Moodle as active. The LRS probe should say `working` once the `lrs` container is up.
3. Sign into Moodle as `amira` and open DA101.
4. Add an external tool. Use LearnOps Deep Linking and choose the graded assessment.
5. Sign in as `imani`. Open that activity in a new window.
6. Submit the quiz. In LearnOps the result is the server score. In Moodle's gradebook, the grade appears only after the sync job reaches `synced` or you can see the reconciliation error if it did not.
7. In the LRS admin, find the statement id shown in Activity Stream.
8. As `amira`, open the atlas and the question table again. The new attempt is included in the counts.
9. Stop the LRS and retry a failed delivery. The row stays failed until the store responds. Start the LRS and retry once. The same statement id is delivered.

## C. Accessibility

Keyboard only: ribbon, workspace, atlas list, start an assessment, choose an answer, submit, read the result. Then run the manual checklist in Accessibility Lab. Record what you actually did. Leave `not_run` on anything you did not do.
