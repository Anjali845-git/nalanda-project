# Putting the test site online

Free **test** site: Supabase (database + photos) and Render (website).
**Sample letters only.** Both sit in Singapore and the free Gemini key may use
data for training, so real citizens' letters must wait for the pilot setup.

Never share the values below in a chat, email, or GitHub.

## 1. Supabase: the database

1. Sign up at https://supabase.com and create a **New project**.
   Name `ngis-test`, region **Southeast Asia (Singapore)**.
2. For the database password press **Generate a password** and save it
   somewhere safe. (Letters and numbers only: symbols break the address below.)
3. When the project is ready press **Connect** and find **Session pooler**
   (port 5432). Copy that address and replace `[YOUR-PASSWORD]`, including the
   brackets, with your password. Keep it for step 2.

Use a new project, not one another app is using.

## 2. Render: the website

1. Sign up at https://render.com.
2. Open https://render.com/deploy?repo=https://github.com/Anjali845-git/nalanda-project/tree/phase-1-foundation
3. Paste the address from step 1 as `NGIS_DATABASE_URL` and deploy. The first
   build takes several minutes.
4. The site's address is at the top of the service page (`https://….onrender.com`).

## 3. Log in

Username `sdo.hilsa` (or `clerk.hilsa`, `dm.nalanda`). The password is
`NGIS_FIRST_PASSWORD` on the service's **Environment** page. Every starting
login shares it, so give it only to people helping you test.

## 4. Optional: let the AI read photos

Make a key at https://aistudio.google.com/apikey and add it on the
**Environment** page as `GEMINI_API_KEY`. Without it, photos arrive and wait for
someone to type them.

## Good to know

- The site sleeps after 15 quiet minutes; the next visit takes about a minute.
- Supabase pauses a free project after about a week without use. Press
  **Resume** in its dashboard.
- If the site won't start, open **Logs** on Render and read the last lines.

## Before real letters

Servers in India, a paid Gemini/Vertex AI setup in an Indian region, plans that
don't sleep, database backups, a separate database login that isn't the owner,
each person's own password, and the office's written agreement.
