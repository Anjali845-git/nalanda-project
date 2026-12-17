# Try NGIS yourself

**Double-click `Try NGIS.command`** in this folder. It opens in your browser.

Username `sdo.hilsa`, password `nalanda123`. Everything in it is made up.

It opens on the **welcome screen** from the original demo (the Madhubani painting). Press **प्रवेश करें · Enter Console**, then log in. The **English** button, top right, switches the whole site.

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

## And the rest

10. **Departments.** Menu → "🏛 विभाग": open and late cases for each department.
11. **Add a department.** Open a case → "✎ विभाग बदलें" → "＋ नया सुझाएँ" → type `बाढ़ राहत`. Then Menu → "⚙ दफ़्तर के नियम" → "✓ हाँ, जोड़ें".
12. **Set your own deadlines.** Same settings page → change the days next to any department.
13. **Escalate.** Open a case → "⬆ ज़िले को भेजें". Log in as `dm.nalanda` (same password) and it's on the district's home page.
14. **Consent.** Open a case → "👤 शिकायतकर्ता और जगह" → "सहमति दर्ज करें". "Withdrawn" permanently erases that citizen's details.
15. **Analytics.** Menu → "📊 विश्लेषण": the block map of Hilsa (click a block to see its cases), where letters go, and month by month.
16. **Schemes.** Menu → "📜 योजनाएँ": central and Bihar schemes for each category, and who a case goes up to.
17. **Licence and invoice.** As `dm.nalanda`: Menu → "🧾 महीने का हिसाब" → fill in the licence form.

To start over with fresh sample letters, delete the folder `api/data/try`.

## Switching the AI on (optional)

Without a key everything above works, using templates and simple rules. To have
AI read the photos and write the emails, save a Gemini API key in a file called
`api/data/gemini-key.txt` and double-click the launcher again. That folder is
never uploaded to GitHub. Use only the sample letters with a free key.
