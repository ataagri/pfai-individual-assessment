# Deployment notes

Written in session 15; carried out in session 16, in the separate deployment AWS account
only (CLAUDE.md, "AWS account for deployment"). No AWS resource exists yet.

## Cognito user pool (M45)

| Setting | Value | Why |
|---|---|---|
| Sign-in identifier | Email | Users log in with their email address |
| Self-registration | On | Anyone can sign up |
| Required attribute | `email`, verified by a code | Proves the person owns the address |
| App client | Confidential (with a secret), authorization code grant | `st.login()` uses OIDC with a client secret |
| Scopes | `openid`, `email`, `profile` | `st.user.sub` and `st.user.email` come from these |
| Callback URLs | `http://localhost:8501/oauth2callback` and the Lightsail HTTPS address + `/oauth2callback` | Must match `redirect_uri` in `secrets.toml` exactly |
| Managed login | On, with a Cognito domain | Cognito's pages do sign-up, verification, login and password reset |

The app reads these settings from `.streamlit/secrets.toml`; `.streamlit/secrets.toml.example`
lists the keys. The app identifies a user by `sub`, never by email.

## Open for session 16

- How the container gets `secrets.toml`: Lightsail passes environment variables, not files.
- Lightsail container service (Micro, one node) and managed PostgreSQL (M49).
