# Security angle

The Security facet runs the Security angle on the diff, per [Running the angles](../../../../procedures/review-facet.md#running-the-angles) in `review-facet.md`. That section sets the candidate fields, the ceiling, and the severity levels. Work through each checklist item explicitly.

### Security

Look for a change that lets untrusted input reach somewhere it should not, or real personal data reach the repository. Five classes, deliberately few.

- **Secrets in the diff:** was a key, token, password, connection string, or private key added to source, a config file, a fixture, or a test? A committed secret is compromised whether or not the file is later changed, so say that rather than suggesting it be edited out.
- **Injection:** does untrusted input reach a SQL query, a shell command, an HTML or template render, or an eval-like call by concatenation or interpolation rather than through a parameterised or escaping API?
- **Authorisation:** does a new or changed entry point read or write something on behalf of a caller without establishing that the caller may? Look for the check the neighbouring handlers make and this one does not.
- **Real personal data in the diff:** was a fixture, seed, test, or mock populated with data that looks real rather than invented? Singapore NRIC and FIN numbers, phone numbers, addresses, full names beside dates of birth, and anything that could belong to an actual person. Generated test data in a real format is fine; data copied from somewhere real is not.
- **Untrusted input into a dangerous sink:** does caller-controlled data reach a filesystem path, an outbound request URL, a deserialiser, or a redirect target without being constrained to something known-safe? This covers path traversal, server-side request forgery, and unsafe deserialisation.

**One floor, otherwise the usual severity rules: a CONFIRMED security finding is always Important.** A finding you cannot verify still posts, labelled PLAUSIBLE, and being about security does not make it Important.
