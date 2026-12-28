# Users and sign-in

Every person signs in with an account of their own: with a password, optionally a second factor,
or through an identity provider (single sign-on). Scripts and services use API tokens instead
([API tokens](../connect/api-tokens.md)).

## The first admin

`LEKTO_ADMIN_USERNAME` (default `admin` in the examples) and `LEKTO_ADMIN_PASSWORD` create an admin
at the start while there is no admin at all. Afterwards they are ignored; they never change an
existing account.

## Accounts

Admins manage the accounts under **Users**:

- **New user** creates an account, with a **Start password** or none (for single sign-on).
- **Roles**: **Admin**, built in, or the roles made under **Users › Roles**. An admin may do
  everything: users and roles, global rules, every space. A user works with the documents of their
  spaces, and with a [role](../use/spaces.md#roles) also keeps master data, the intake or the
  system. The last active admin cannot lose the role, be deactivated or deleted.
- **Deactivate** keeps the account but lets it do nothing: no sign-in, no API token, no rights.
  Lekto asks first, as when you give up your own role **Admin**; only another admin can give you
  back your own role or account.
- **Reset password** sets a new one and ends the user's sessions; with
  **Also revoke all API tokens** their tokens end too, with the webhooks created through them
  ([Revoking](../connect/api-tokens.md#revoking)).
- **Remove second factor** and **Remove link** (to the identity provider) help someone who lost
  their authenticator or their provider account. For your own account both are under
  **Settings › Sign-in**.
- **Delete user** asks what becomes of the spaces they leave behind: the documents of their
  personal space move into another space; a shared space they alone edit goes with them
  (**Delete with the user**, if empty), moves its documents (**Move the documents, then delete**)
  or gets another editor (**New editor, the space stays**). Their sign-in data, profile, lenses,
  webhooks and personal space go; the user stays, deleted. A deleted user signs in to nothing and
  is offered for nothing, and wherever the history names them (**Uploaded by**, versions, the
  trash) the name stands as **Jane Doe (deleted)**. Their username and display name stay
  taken.
- Deactivating or deleting a user pauses the mail and folder rules that take items for them. The
  rules stay paused after **Activate**, until someone switches them on. A
  mailbox or folder whose fallback takes everything for them takes nothing without a rule from then
  on and says why, until someone who keeps the intake chooses its fallback again.
- The rules of a space that goes with a deleted user go too; other rules that file into it, or use
  a webhook of the user, are paused.
- **Deleted** folds the deleted users away at the end of the list. **Restore** brings one back,
  deactivated and with the role **User** and no other roles, even if they were an admin (an admin
  makes them one again, as for any user), with a new, empty personal space and nothing else: no
  password, profile, spaces, lenses or webhooks. Activate them and set a password as for any user.
  To give a deleted user's name to someone again, restore that user.

Each person manages their own sign-in in **Settings › Sign-in**: the password, the second
factor, the link to the identity provider and their sessions.

## Passwords

A password has 12 to 256 characters and is not the username; there are no rules about character
classes. **Change password** asks for the current one; **Also revoke all API tokens** ends the
person's tokens with it, and the webhooks created through them
([Revoking](../connect/api-tokens.md#revoking)).

Failed sign-ins slow down: from the sixth failure on, an account waits a second before the next
attempt, doubling up to 15 minutes; it is never locked for good. An address with 30 failures
within 15 minutes is blocked for 15 minutes, for wrong attempts only: a correct sign-in from there
still works, so many people behind one address lock nobody out. A browser in which someone signed
in with the password becomes a known device: guesses from elsewhere then slow down the account,
but not that browser.

## Second factor

**Second factor (TOTP)** in **Settings › Sign-in** adds a code from an authenticator app:
**Set up**, scan the QR code, **Confirm with a code**. Lekto then shows ten recovery codes, once;
closed before you copied them, it asks first. Each signs in one time in place of a code.
**Generate new codes** replaces them. Turning the second factor off needs a current code or a
recovery code, or an admin (**Remove second factor**). After a change of `LEKTO_SECRET_KEY` Lekto
can check no code any more and says so: sign in with a recovery code, turn the second factor off
with another one, and set it up again.

## Sessions

A session ends when unused for `LEKTO_SESSION_IDLE_TIMEOUT` (a day), after
`LEKTO_SESSION_MAX_AGE` (30 days), at sign-out, when the account is deactivated and when the
password changes. **End other sessions** in **Settings › Sign-in** signs out every other browser.

## Single sign-on

Lekto signs people in through one OpenID Connect provider:

1. Register a client at the provider with the redirect URI
   `<LEKTO_PUBLIC_URL>/api/v1/auth/oidc/callback`.
2. Set `LEKTO_PUBLIC_URL`, `LEKTO_OIDC_ISSUER`, `LEKTO_OIDC_CLIENT_ID` and
   `LEKTO_OIDC_CLIENT_SECRET` ([Configuration](../reference/configuration.md)).
3. The sign-in page shows a button for the provider (`LEKTO_OIDC_DISPLAY_NAME`).

An account is linked to the provider's account by the provider and its subject, never by e-mail.
A signed-in person links their account with **Link account** in **Settings › Sign-in**, after
their password. A provider account without a link is refused, unless `LEKTO_OIDC_AUTO_CREATE`
creates a user for it, named by the claim `LEKTO_OIDC_USERNAME_CLAIM` (a taken name is refused);
the provider's name and e-mail fill the new profile. With single sign-on Lekto asks no second
factor of its own: the provider does. **Remove link** needs a password of Lekto, so the person can
still sign in.

With `LEKTO_OIDC_GROUPS_CLAIM` the provider's groups give the roles of linked users, at every
sign-in, at creating and at linking: a group gives the role of the same name, regardless of case,
and with `LEKTO_OIDC_ADMIN_GROUP` its members are admins and the others users. Their roles are
then changed at the provider and count from the next sign-in; Lekto shows them, marked
**from the identity provider** ([Roles from the identity provider](../use/spaces.md#roles-from-the-identity-provider)).
A token without the claim names no groups, as providers leave out an empty one: the user loses
their roles, and the admin role unless they are the last active admin. Groups the provider sends
elsewhere because there are too many of them (an overage, `_claim_names` in the token), or a claim
that holds no names, leave the roles as they are, with a warning in the log.

## Profile

**Settings › Profile** holds a person's display name, shown instead of the username, and what
only they and admins see: other names, birth date, e-mail and their own identifiers (an IBAN, a
tax ID). Other names are kept on one line each, and the same name, whatever its case, once. When
any of it stands in a document, Lekto knows the document is theirs. Of the profile, only the
display name goes to the language model.
