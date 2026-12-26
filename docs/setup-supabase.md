# Setting up sign-in and the database

About 25 minutes, once. Sellers sign in with their Google account; the database (Supabase) keeps each business's data separate.

Keep the **Client secret** and **cookie secret** below private: paste them only where these steps say. The Supabase **publishable key** is safe to make public (the privacy rules protect the data), but it still doesn't go in GitHub.

## 1. Create the tables and privacy rules (Supabase)

1. In Supabase, open your project and click **SQL Editor** in the left menu, then **New query**.
2. Paste all of [`supabase/setup.sql`](../supabase/setup.sql) and click **Run**. If Supabase warns about "destructive operations", click **Run query**: the script only creates tables and rules.
3. You should see "Success. No rows returned".
4. When the app is updated (for example, the Chrome extension added two tables in Dec 2026), run the whole file again. It only adds what is missing and never deletes your data.

## 2. Make a Google sign-in key (Google Cloud)

1. Go to [console.cloud.google.com](https://console.cloud.google.com) and sign in with the Google account the business uses.
2. At the top, click the project picker, then **New project**. Name it `BoboGears Forecast` and click **Create**. Make sure it's selected.
3. In the search bar, type **Google Auth Platform** and open it. Click **Get started**:
   - App name: `BoboGears Forecast`. User support email: your email.
   - Audience: **External**.
   - Contact email: your email. Tick the agreement and click **Create**.
4. In the left menu, click **Audience**, then **Publish app** and confirm. (The app only asks for name and email, which needs no review from Google.)
5. In the left menu, click **Clients**, then **Create client**:
   - Application type: **Web application**. Name: `Streamlit app`.
   - Under **Authorized redirect URIs**, click **Add URI** and paste:
     `https://bobogears-demand-forecast.streamlit.app/oauth2callback`
   - Click **Create**.
6. A box shows the **Client ID** and **Client secret**. Copy both somewhere private. You need them in steps 3 and 4.

## 3. Let Supabase accept Google sign-ins

1. In Supabase, go to **Authentication > Sign In / Providers** and click **Google**.
2. Turn on **Enable Sign in with Google**.
3. **Client IDs**: paste the Client ID. **Client Secret**: paste the Client secret.
4. Turn on **Skip nonce checks**. (Streamlit handles that check itself during the Google sign-in, so Supabase can't repeat it.)
5. Click **Save**.

## 4. Give the app its settings (Streamlit)

Do this after the pull request is merged.

1. In Supabase, click **Connect** at the top of your project (or **Settings > API Keys**). Copy the **Project URL** and the **publishable key** (starts with `sb_publishable_`). Never use the **secret** key.
2. Go to [share.streamlit.io](https://share.streamlit.io), click the three dots next to the app, then **Settings > Secrets**, and paste this, filling in your values:
   ```toml
   SUPABASE_URL = "https://your-project.supabase.co"
   SUPABASE_KEY = "sb_publishable_..."

   [auth]
   redirect_uri = "https://bobogears-demand-forecast.streamlit.app/oauth2callback"
   cookie_secret = "any long random text, 40+ characters"
   client_id = "your Client ID from step 2"
   client_secret = "your Client secret from step 2"
   server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
   expose_tokens = ["id"]
   ```
   For `cookie_secret`, use a password generator or mash the keyboard: it just has to be long and random.
3. Click **Save**. The app restarts and shows **Sign in with Google**.

## Running on your laptop instead

Put the same text in `.streamlit/secrets.toml` (it is in `.gitignore`, so it never goes to GitHub), change `redirect_uri` to `http://localhost:8501/oauth2callback`, and add that same address under **Authorized redirect URIs** in step 2.5.

Without any of these settings, the app still works, but forgets files when you close the tab.
