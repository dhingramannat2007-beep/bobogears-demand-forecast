# Setting up sign-in and the database (Supabase)

About 10 minutes, once. You need a free Supabase account and the project you made in it.

## 1. Create the tables and privacy rules

1. In Supabase, open your project and click **SQL Editor** in the left menu.
2. Click **New query**.
3. Open [`supabase/setup.sql`](../supabase/setup.sql) on GitHub, copy all of it, and paste it in.
4. Click **Run**. You should see "Success. No rows returned".

Why: this creates one table per kind of Blinkit file, plus the rules that stop one business from seeing another's rows.

## 2. Make sign-in send a 6-digit code

The app asks for a code, not a link, because a link can't come back into the Streamlit page.

1. Go to **Authentication > Emails** (or **Email Templates**).
2. Open **Magic link or OTP**. Replace the message body with:
   ```html
   <h2>Your BoboGears sign-in code</h2>
   <p>Enter this code: <strong>{{ .Token }}</strong></p>
   ```
3. Do the same for **Confirm sign up**.
4. Save both.

## 3. Give the app the address and the public key

1. In Supabase, click **Connect** at the top of your project (or **Settings > API Keys**).
2. Copy the **Project URL** and the **publishable key** (starts with `sb_publishable_`). Supabase says this key is safe to make public, because the privacy rules from step 1 do the protecting. Never copy the **secret** key anywhere.
3. Go to [share.streamlit.io](https://share.streamlit.io), click the three dots next to your app, then **Settings > Secrets**, and paste:
   ```toml
   SUPABASE_URL = "https://your-project.supabase.co"
   SUPABASE_KEY = "sb_publishable_..."
   ```
4. Save. The app restarts with sign-in turned on.

To run it on your laptop instead, put the same two lines in `.streamlit/secrets.toml`. That file is in `.gitignore`, so it never goes to GitHub.

## Email limits (read before inviting other sellers)

Supabase's built-in email only sends to people in your Supabase team, and only 2 emails an hour. That's fine for BOBO Gears. Before other sellers join, connect an email service under **Authentication > SMTP Settings**. Supabase lists Resend, Brevo, Postmark, ZeptoMail, AWS SES and SendGrid; most have a free tier and need a domain name.
