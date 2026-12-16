# Try NGIS yourself

**Double-click `Try NGIS.command`** in this folder. It opens in your browser.

Username `sdo.hilsa`, password `nalanda123`. Everything in it is made up.

Do these in order, about 5 minutes:

1. **Home page.** You see today's work, and a red box: one officer hasn't replied.
2. **A photo with no typing.** Open a letter marked "👆 विभाग चुनें". Look at the photo, tap पेंशन or शिक्षा. It's a case now.
3. **Add your own photo.** Home → "नया पत्र जोड़ें" → "कंप्यूटर से फ़ोटो चुनें" → pick anything from `api/samples/letters/`.
4. **Ask what to do.** Open the हैंडपंप (water) case → "💡 अब क्या करूँ?".
5. **Write to the officer.** Same case → "✍ ईमेल लिखें" → switch Hindi/English → "✓ मैंने भेज दिया".
6. **Chase a reply.** Home → the red box → "🔔 याद दिलाएँ", or type what they said and press "✓ जवाब आ गया".
7. **Ask the rules.** Menu (your name, top right) → "📖 नियम पूछें" → type `हैंडपंप खराब है, कितने दिन में ठीक होगा`.
8. **See that it's healthy.** Menu → "🩺 सब ठीक है?".
9. **See the month.** Menu → "🧾 महीने का हिसाब". Type any yearly fee and watch the total.

To start over with fresh sample letters, delete the folder `api/data/try`.

## Switching the AI on (optional)

Without a key everything above works, using templates and simple rules. To have
AI read the photos and write the emails, save a Gemini API key in a file called
`api/data/gemini-key.txt` and double-click the launcher again. That folder is
never uploaded to GitHub. Use only the sample letters with a free key.
