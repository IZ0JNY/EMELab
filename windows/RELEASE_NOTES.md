## EMELab 0.4 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.4.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.4-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🎯 Tracking con i Controller dal firmware più vecchio (4.x e 5.x):** se il Controller non accetta la lettura in blocco, EMELab gli chiedeva oltre 50 valori uno alla volta a ogni giro. I giri diventavano troppo lunghi e la parabola in movimento veniva fermata con «il PC è rimasto fermo». Ora a ogni giro legge posizione, limiti e corrente, e gli altri valori a turno. La protezione resta uguale: dopo 3,5 secondi senza controllo EMELab ferma tutto, e ora dice se è in ritardo il Controller o EMELab. Col firmware 6.x non cambia niente.
- **🖥️ Tracking sugli schermi più stretti:** scritte tagliate e sovrapposte («Confermo questi limiti», «Scollega», «Fascio e bersaglio», le Protezioni). Ora i riquadri di destra vanno sotto e si legge tutto; anche nelle altre schede numeri, pulsanti e tabelle non vengono più tagliati. Sugli schermi grandi non cambia niente.
- **🌙 Luna, mappa:** il nome di un mare vicino al bordo poteva essere tagliato. Ora resta sempre dentro la mappa.
- **📋 Registro tecnico dei collegamenti:** in 🧭 Assistente si crea un file con i problemi di collegamento (Controller, WSJT-X, nanoHam, SDRconnect, GPSDO, internet) e le versioni di firmware e programmi, da spedire a mano quando serve aiuto. EMELab non invia niente da solo.
- **📟 Radio e ⌨️ CW:** le due schede non ci sono più. L'elenco dei transverter è in 🏠 Stazione.
- **🛒 Mercato componenti:** 124 prodotti nuovi.

### 🇬🇧 What's new
- **🎯 Tracking with controllers on older firmware (4.x and 5.x):** when the controller refuses the block reading, EMELab asked it for over 50 values one at a time in every round. The rounds became too long and the moving dish was stopped with «the PC stood still». Now each round reads position, limits and current, and the other values in turn. The protection is the same: after 3.5 seconds without control EMELab stops everything, and it now says whether the controller or EMELab is late. Nothing changes with firmware 6.x.
- **🖥️ Tracking on narrower screens:** cut and overlapping words («I confirm these limits», «Disconnect», «Beam and target», the Protections). Now the boxes on the right go below and everything can be read; in the other tabs too numbers, buttons and tables are no longer cut. Nothing changes on large screens.
- **🌙 Moon, map:** the name of a mare near the edge could be cut. Now it always stays inside the map.
- **📋 Technical log of the links:** 🧭 Assistant makes a file with the connection problems (controller, WSJT-X, nanoHam, SDRconnect, GPSDO, internet) and the versions of firmware and programs, to be mailed by hand when help is needed. EMELab sends nothing by itself.
- **📟 Radio and ⌨️ CW:** the two tabs are gone. The transverter list is in 🏠 Station.
- **🛒 Market Survey:** 124 new products.

## EMELab 0.3 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.3.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.3-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🟡 EVE:** nella tabella dei bersagli Tau A, Cas A e Cyg A erano descritti rispetto a Venere («3–4 volte», «poco più»), ma Venere cambia molto con la distanza e i numeri accanto dicevano altro. Ora la descrizione è sempre vera. «Più alto (oggi)» era spesso il passaggio di domani, e per Venere poteva differire di un grado dalla riga in alto: ora è «Prossimo punto più alto», con la data e un solo numero. Lo stesso in Assistente per il Sole («culmina domani»).
- **🎯 Tracking, centra col rumore:** mentre EMELab verificava una correzione il grafico si abbassava e i numeri degli assi si accavallavano, e a volte il grafico spariva per un istante. Ora si legge e resta fermo.
- **🎯 Avviso di ricentrare:** dopo una correzione riuscita EMELab doveva sorvegliare il rumore e avvisare quando cala o dopo 10 minuti, ma l'avviso non partiva mai. Ora funziona. La parabola si muove sempre e solo coi tuoi pulsanti.
- **🎯 Tracking, risposta persa sul cavo:** se il Controller non rispondeva a una sola lettura (capita sulla linea seriale), un pulsante premuto in quell'istante, per esempio un passo di offset, veniva rifiutato con «Controller non collegato», e se si perdeva la conferma di un comando EMELab fermava mappa del rumore e tracking. Ora il comando passa, ripetuto fino a tre volte; se il Controller tace per 2,5 secondi EMELab ferma tutto, come prima.
- **🌡️ Mappa termica della Luna:** nuove profondità da cui arriva il rumore: 44 cm a 10GHz, 18 cm a 24GHz, 9,3 cm a 47GHz, 5,8 cm a 76GHz, tarate sulle curve di Di Carlofelice e Tognolatti (2021). Sopra i 37 GHz sono una previsione. Cambia di poco anche la correzione da aggiungere dopo la centratura col rumore.
- **🌕 Temperatura della Luna:** la variazione nel mese ora va d'accordo con la mappa termica: ±8 K a 10GHz (prima 18), ±17 K a 24GHz (prima 36), ±29 K a 47GHz (prima 60), ±41 K a 76GHz (prima 75), col massimo da 3,9 a 2,5 giorni dopo la Luna piena. La media resta uguale. Sopra i 37 GHz è una previsione. Il rumore lunare atteso cambia di pochi decimi di dB; le misure già salvate restano come sono.
- **📅 Orari e date fermi:** il «Giorno migliore» per Venere in EVE, l'ora del Sole e della Luna più alti in LNA e in Assistente e le finestre della Luna in Assistente cambiavano di poco secondo quando aprivi la pagina. Ora sono giusti al giorno e al minuto. In Luna e in Assistente il perigeo spariva un'ora e mezza prima, e gli eventi dopo il cambio dell'ora legale erano scritti un'ora indietro.
- **🗓️ Pianificatore:** a passaggio già iniziato, «Inizio» e «Ore» partivano dall'ora attuale, e l'ultimo passaggio era tagliato alla fine del periodo. Ora sono quelli veri, e il momento migliore è sempre ancora da venire, anche in Assistente («Con chi posso fare QSO in questa finestra?»). Nella classifica dei corrispondenti margine, probabilità e momento migliore sono gli stessi delle finestre, con la correzione appresa dai tuoi QSO. La probabilità è scritta allo stesso modo ovunque (al massimo 99 %) e il meteo di una stessa ora è uguale a quello di 🌧️ Meteo e pioggia.
- **🧭 Assistente, «Pianificare un QSO»:** apriva sempre un errore. Ora le finestre della Luna e la classifica dei corrispondenti funzionano. Il messaggio per lo sked dà gli stessi numeri della tabella e propone solo l'orario con la Luna visibile da entrambi. La distanza della Luna è quella dalla tua stazione, come nelle altre schede.
- **🔢 Stessi numeri in tutte le schede:** «Meteo da te adesso» in Assistente, 🌙 Luna e Volta celeste era quello dell'ora intera e non di adesso, e con la Luna bassa l'elevazione in Nuova misura, Live, Dpol e Volta celeste era un decimo di grado più bassa che in Luna e in Tracking. Lo stesso valeva per Venere in alto nella scheda EVE, per le stazioni DX in Dpol, per il log dei QSO e per il «Momento migliore» in Segnale del Pianificatore, e il «Y atteso» di Sun/Moon Noise usava sempre un'aria standard invece del meteo di adesso. Ora coincidono, e dove il calcolo usa l'atmosfera standard (EVE, LNA, Echo, le probabilità di QSO in Pianificatore e Assistente, o quando mancano le previsioni) c'è scritto.
- **🌦️ Previsioni meteo che non tornavano:** se internet non rispondeva una volta, EMELab non chiedeva più le previsioni fino al riavvio, e Assistente, Luna, Volta celeste, Sun/Moon Noise e «Segnale» del Pianificatore restavano sull'aria standard. Ora dopo un minuto basta riaprire l'Assistente, o la scheda che le usa, e le richiede; quelle più vecchie di mezz'ora vengono rilette. Cambiando il locator non resta più il meteo del posto vecchio. Lo stesso per l'immagine del Sole (restava vuota 15 minuti) e per la versione più recente di SDRconnect (12 ore).
- **💾 File occupati per un istante:** Windows a volte rifiuta un file mentre un altro programma lo legge, ed EMELab rinunciava subito. Una finestra chiusa a mano poteva ricomparire all'avvio seguente. Ora ci riprova, e chiudendo EMELab la parabola in movimento viene fermata comunque.
- **🔲 nanoHam, «Nascondi le NanoHam non collegate»:** premuto, bloccava la pagina. Ora funziona.
- **📊 Analisi:** una misura del Sole con l'ora sbagliata (Sole sotto l'orizzonte) faceva scrivere «nan dB/K» nella media. Ora quella misura non viene contata.
- **📒 Diario misure, 📡 Log QSO, 📈 Grafici con tanti dati:** troppi decimali nelle tabelle, una voce di legenda per ogni QSO che rimpiccioliva la mappa, colori delle bande diversi dal solito nei grafici, e la direzione del Sole accanto alle misure di cielo freddo e di terra. Corretti.
- **🗂️ Clic veloci tra le schede:** passando in fretta da una scheda all'altra i campi potevano tornare alla prima scelta e restare salvati così (per esempio il TWT dei 24GHz diventava SSPA). Corretto in tutte le schede. Controlla una volta la tua scelta in ⚡ RF Power.
- **🕒 Orologio di EVE, Dpol, Volta celeste e Mappa termica:** premendo un pulsante proprio al cambio del minuto l'ora poteva fermarsi da sola. Ora si ferma solo se la cambi tu.
- **🖱️ Pressioni e scelte perse:** se una parte della pagina si aggiornava da sola proprio in quell'istante, un clic poteva non fare nulla, oppure il comando partiva ma la pagina restava com'era. Visto in Assistente con «Pianificare un QSO», poteva capitare in tutte le schede. Ora arriva sempre.
- **🧩 Riquadri nel posto sbagliato:** col PC molto carico, cambiando vista poteva capitare che un grafico sparisse e i riquadri che si aggiornano da soli finissero sopra altri, fino al clic successivo, oppure che mancasse la fine della pagina (in EVE la tabella «Finestre migliori»). Visto in Sun/Moon Noise ed EVE, poteva capitare in tutte le schede. Ora la pagina arriva sempre intera.
- **📂 Sezioni che si chiudevano da sole:** quando un avviso in alto spariva (per esempio «Previsioni non disponibili»), le sezioni aperte sotto si richiudevano e le schede interne tornavano alla prima. Ora restano come le hai lasciate.
- **🧮 Calcolatore QE / SQE:** col Sole e la Luna bassi proponeva un cielo freddo più caldo della terra (331 K) e non dava nessun risultato. Ora sotto i 10° parte dal valore a 30°. In ❄️ Cold Sky la scritta sotto la mappa dice perché il punto è a 40° quando la Luna è bassa.
- **🖨️ Stampa PDF:** nel diario e nel log alcune scritte e intestazioni erano tagliate. Ora si leggono intere. Sulle etichette QSL il modo è «Q65» e non «MFSK», e gli indirizzi lunghi vanno a capo.
- **📡 GPSDO, porta seriale:** «📥 Leggi» dava un errore. Ora mostra fix, satelliti e ora.
- **🌌 Volta celeste:** all'alba e al tramonto scriveva «crepuscolo» anche col Sole già sopra l'orizzonte. Ora scrive «giorno».

### 🇬🇧 What's new
- **🟡 EVE:** in the target table Tau A, Cas A and Cyg A were described against Venus («3–4 times», «a little more»), but Venus changes a lot with its distance and the numbers beside them said otherwise. Now the description always holds. «Highest (today)» was often tomorrow's transit, and for Venus it could be a degree away from the line above: now it is «Next highest point», with its date and one single number. The same in the Assistant for the Sun («culminates tomorrow»).
- **🎯 Tracking, centre on the noise:** while EMELab checked a correction the chart became lower and the axis numbers ran into each other, and at times the chart vanished for a moment. Now it can be read and stays put.
- **🎯 Time to centre again:** after a good correction EMELab should watch the noise and tell you when it drops or after 10 minutes, but the notice never came. Now it works. The dish still moves only with your own buttons.
- **🎯 Tracking, an answer lost on the cable:** if the Controller missed a single reading (it happens on the serial line), a button pressed in that instant, for example an offset step, was refused with «Controller not connected», and if the confirmation of a command was lost EMELab stopped the noise map and the tracking. Now the command goes through, sent up to three times; if the Controller is silent for 2.5 seconds EMELab stops everything, as before.
- **🌡️ Moon heat map:** new depths the noise comes from: 44 cm at 10GHz, 18 cm at 24GHz, 9.3 cm at 47GHz, 5.8 cm at 76GHz, fitted to the curves of Di Carlofelice and Tognolatti (2021). Above 37 GHz they are a prediction. The correction to add after centring on the noise changes a little too.
- **🌕 Moon temperature:** its swing over the month now agrees with the heat map: ±8 K at 10GHz (was 18), ±17 K at 24GHz (was 36), ±29 K at 47GHz (was 60), ±41 K at 76GHz (was 75), with the maximum 3.9 to 2.5 days after full Moon. The mean stays the same. Above 37 GHz it is a prediction. The expected Moon noise changes by a few tenths of a dB; measurements already saved stay as they are.
- **📅 Times and dates that stay put:** the «Best day» for Venus in EVE, the time of the highest Sun and Moon in LNA and in the Assistant and the Moon windows in the Assistant changed a little with the moment you opened the page. Now they are right to the day and to the minute. In the Moon tab and in the Assistant the perigee vanished an hour and a half early, and the events after the change to summer time were written one hour behind.
- **🗓️ Planner:** with a pass already under way, «Start» and «Hours» counted from the current hour, and the last pass was cut at the end of the period. Now they are the true ones, and the best moment is always still to come, in the Assistant too («Who can I work in this window?»). In the ranking of partners the margin, probability and best moment are the same as in the windows, with the correction learned from your QSOs. The probability is written the same way everywhere (99 % at most) and the weather of a given hour is the same as in 🌧️ Weather and rain.
- **🧭 Assistant, «Plan a QSO»:** it always opened an error. Now the Moon windows and the ranking of partners work. The sked message gives the same numbers as the table and proposes only the time when the Moon is up at both ends. The Moon distance is that from your station, as in the other tabs.
- **🔢 Same numbers in every tab:** «Weather at your place now» in the Assistant, 🌙 Moon and Sky dome was that of the whole hour, not of now, and with the Moon low its elevation in New measurement, Live, Dpol and Sky dome was a tenth of a degree lower than in Moon and Tracking. The same was true for Venus at the top of the EVE tab, for the DX stations in Dpol, for the QSO log and for the «Best moment» in the Planner's Signal, and the «Expected Y» of Sun/Moon Noise always used a standard air instead of the weather of now. Now they agree, and where the calculation uses the standard atmosphere (EVE, LNA, Echo, the QSO probabilities in Planner and Assistant, or when there is no forecast) it is written.
- **🌦️ Weather forecast that never came back:** if the internet did not answer once, EMELab no longer asked for the forecast until restarted, and the Assistant, Moon, Sky dome, Sun/Moon Noise and the Planner's «Signal» stayed on the standard air. Now after a minute it is enough to open the Assistant again, or the tab that uses it, and it is asked for; one older than half an hour is read again. After changing the locator the weather of the old place no longer stays. The same for the picture of the Sun (it stayed empty for 15 minutes) and for the latest version of SDRconnect (12 hours).
- **💾 Files busy for an instant:** Windows sometimes refuses a file while another program reads it, and EMELab gave up at once. A window closed by hand could come back at the next start. Now it tries again, and when EMELab is closed a moving dish is stopped in any case.
- **🔲 nanoHam, hiding the boards not connected:** pressing the switch froze the page. Now it works.
- **📊 Analysis:** a Sun measurement with a wrong time (Sun below the horizon) made the average read «nan dB/K». Now that measurement is not counted.
- **📒 Measurement log, 📡 QSO log, 📈 Charts with a lot of data:** too many decimals in the tables, one legend entry per QSO that made the map small, band colours different from the usual ones in the charts, and the direction of the Sun beside cold-sky and ground readings. Fixed.
- **🗂️ Quick clicks between tabs:** going quickly from one tab to another, the fields could go back to their first option and stay saved so (for example the 24GHz TWT became an SSPA). Fixed in every tab. Check your choice in ⚡ RF Power once.
- **🕒 Clock of EVE, Dpol, Sky dome and Heat map:** pressing a button right as the minute changed could stop the time by itself. Now it stops only when you change it.
- **🖱️ Lost clicks and choices:** if a part of the page refreshed by itself in that very instant, a click could do nothing, or the command ran but the page stayed as it was. Seen in the Assistant with «Plan a QSO», it could happen in every tab. Now it always gets through.
- **🧩 Boxes in the wrong place:** with a very busy PC, changing view could make a chart vanish and the boxes that refresh by themselves land over other ones, until the next click, or leave out the end of the page (in EVE the «Best windows» table). Seen in Sun/Moon Noise and EVE, it could happen in every tab. Now the page always arrives whole.
- **📂 Sections that closed by themselves:** when a warning above went away (for example «Forecast not available»), the open sections below closed and the inner tabs went back to the first one. Now they stay as you left them.
- **🧮 QE / SQE calculator:** with the Sun and the Moon low it suggested a cold sky warmer than the ground (331 K) and gave no result. Now below 10° it starts from the value at 30°. In ❄️ Cold Sky the text below the map says why the point is at 40° when the Moon is low.
- **🖨️ PDF prints:** in the measurement log and the QSO log some texts and headers were cut. Now they can be read whole. On the QSL labels the mode is «Q65», not «MFSK», and long addresses wrap.
- **📡 GPSDO, serial port:** «📥 Read» gave an error. Now it shows fix, satellites and time.
- **🌌 Sky dome:** at sunrise and sunset it said «twilight» even with the Sun already up. Now it says «day».

## EMELab 0.2.9 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.9.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.9-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📐 Menu fermo:** il menu in alto e la colonna a sinistra sono nello stesso punto in tutte le schede, come in Tracking.
- **🔎 Tutte le schede ricontrollate,** in italiano e in inglese, anche nelle finestre extra: scritte tagliate o sovrapposte, pulsanti non allineati, unità e titoli mancanti nei grafici, date e testi non tradotti.
- **🛑 STOP durante «Applica offset»:** premuto subito dopo «Applica offset» poteva essere ignorato, e il tracking ripartiva da solo. Ora ferma tutto in qualunque istante, e il pulsante resta visibile anche nelle altre schede. «Applica offset» non rinuncia più da solo se il PC è molto carico.
- **🎯 STOP durante la mappa del rumore:** premuto nell'istante esatto di un passo, l'offset poteva restare spostato di 0,25°. Ora torna sempre al valore di partenza. La parabola restava comunque ferma.
- **🧮 Calcolatore QE / SQE:** i valori scritti a mano non si perdono più cambiando tra Sole, Luna, Terra e cielo freddo, e TQ resta in arancione finché non lo cambi tu.
- **📉 Statistiche QSO:** negli istogrammi mancava il QSO con il valore più alto.
- **🗺️ Mappe e cielo:** i nomi non si coprono più tra loro e non si tagliano ai bordi in Volta celeste, in Dpol, sulla Luna e su Venere.
- **📈 Errore di tracking:** nei primi minuti l'asse ripeteva la stessa ora senza i secondi, e la scritta HPBW/10 finiva sotto la legenda.
- **🌙 Finestra utile:** a passaggio già iniziato l'ora «dalle» e la durata partivano dall'ora attuale. Ora sono quelle vere.
- **🟡 EVE:** il disturbo del Sole era calcolato con un flusso presunto troppo basso (200 SFU invece di 600).
- **🌙 Luna, perigeo e apogeo:** all'apogeo l'eco ora si legge −2.3 dB, più debole, come in Assistente (prima +2.3).
- **📋 Tabelle:** note e fonti si leggono intere in RF Power, GPSDO, Mercato componenti e Libreria Componenti.
- **📊 Analisi:** «Superficie della parabola» dava una perdita invece di un guadagno se nella configurazione mancava l'errore RMS.
- **📡 Centra col rumore:** il riquadro non si taglia più se SDRconnect si chiude dopo una mappa. Durante mappa, mesh e croce la pagina non rallenta più a ogni passo. Una sola risposta in ritardo del Controller le interrompeva e l'offset restava spostato: ora EMELab aspetta la successiva.
- **🧹 Cambio scheda:** a volte un pulsante della scheda appena lasciata restava dentro quella nuova. Ora non succede più.
- **💾 Scelte salvate da sole:** cambiando scheda, l'amplificatore scelto in RF Power poteva essere sostituito, e le coordinate in Stazione spostate al centro del locator, senza toccare niente. Ora si salva solo quello che scegli tu.
- **🔗 Datasheet e testi in inglese:** con EMELab in inglese alcuni link ai datasheet non si aprivano e alcune parole erano sbagliate.
- **🔢 Numeri:** uno scarto nullo non si legge più «−0.000», né in Tracking né nelle altre schede. In Dpol, di giorno, la rotazione a 144 MHz si leggeva «1.01e+03»: ora «1010». Alcuni testi non erano d'accordo con i numeri accanto (Dpol, buchi neri, Venere, LNA raffreddato, perigeo, guida, aiuti): corretti.
- **📍 Locator** sempre in maiuscolo, anche quando cambi le coordinate a mano.

### 🇬🇧 What's new
- **📐 Steady menu:** the top menu and the left column are at the same point in every tab, as in Tracking.
- **🔎 Every tab checked again,** in Italian and in English, in the extra windows too: cut or overlapping texts, buttons out of line, missing units and axis titles in the charts, dates and texts not translated.
- **🛑 STOP during «Apply offset»:** pressed right after «Apply offset» it could be ignored, and the tracking started again by itself. Now it stops everything at any moment, and the button stays in sight in the other tabs too. «Apply offset» no longer gives up by itself when the PC is very busy.
- **🎯 STOP during the noise map:** pressed in the very instant of a step, the offset could stay moved by 0.25°. Now it always goes back to its starting value. The dish stayed still in any case.
- **🧮 QE / SQE calculator:** the values typed by hand are no longer lost when you switch between Sun, Moon, ground and cold sky, and TQ stays orange until you change it.
- **📉 QSO statistics:** the histograms left out the QSO with the highest value.
- **🗺️ Maps and sky:** the names no longer cover each other and are no longer cut at the edges in Sky dome, in Dpol, on the Moon and on Venus.
- **📈 Tracking error:** the HPBW/10 label was hidden under the legend.
- **🌙 Useful window:** with the pass already going on, «from» and the duration started at the current hour. Now they are the true ones.
- **🟡 EVE:** the disturbance of the Sun was worked out with an assumed flux that was too low (200 SFU instead of 600).
- **🌙 Moon, perigee and apogee:** at apogee the echo now reads −2.3 dB, weaker, as in Assistant (it was +2.3).
- **📋 Tables:** notes and sources are shown whole in RF Power, GPSDO, Market Survey and Device Library.
- **📊 Analysis:** «Dish surface» gave a loss instead of a gain if the setup had no RMS error.
- **📡 Centre on the noise:** the box is no longer cut if SDRconnect closes after a map. During map, mesh and cross the page no longer slows down at every step. A single late answer of the Controller ended them and the offset stayed moved: now EMELab waits for the next one.
- **🧹 Changing tab:** at times a button of the tab just left stayed inside the new one. It no longer happens.
- **💾 Choices saved by themselves:** changing tab, the amplifier chosen in RF Power could be replaced, and the coordinates in Station moved to the centre of the locator, without touching anything. Now only what you choose is saved.
- **🔗 Datasheets and English texts:** with EMELab in English some datasheet links did not open and some words were wrong.
- **🔢 Numbers:** a value of zero no longer reads «−0.000», in Tracking and in the other tabs. In Dpol, by day, the rotation at 144 MHz read «1.01e+03»: now «1010». Some texts did not agree with the numbers beside them (Dpol, black holes, Venus, cooled LNA, perigee, guide, help texts): corrected.
- **📍 Locator** always in capitals, also when you change the coordinates by hand.

## EMELab 0.2.8 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.8.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.8-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🎯 Tracking in una sola schermata:** quadranti AZ ed EL nuovi, affiancati e uguali, con la parabola disegnata; posizione e bersaglio grandi, protezioni una per riga (quella che scatta diventa rossa), pulsanti allineati, scritte ferme mentre i numeri cambiano. Dei motori resta solo la corrente.
- **👁 Dove guardi:** in AZIMUTH, «In alto» gira il disegno secondo la direzione in cui guardi davanti allo schermo (guardi a sud, sud in alto). Gira solo il disegno: numeri, limiti, offset e comandi restano quelli.
- **🎮 Applica offset:** porta l'offset nello zero degli encoder del Controller e lo rimette a 0. La parabola si ferma, resta dov'è, e il tracking riprende da solo. Provato solo con un Controller simulato.
- **📡 Avvia radiometro:** se non parte dice perché: SDRconnect chiuso, fermo, o che non manda i dati IQ. EMELab lascia SDRconnect in modo regolare quando si chiude.
- **🖥️ Finestra:** EMELab si riapre sullo stesso monitor, nello stesso punto e a schermo intero se lo era. «Apri in un'altra finestra» è nella barra laterale.
- **🟡 EVE:** nuovo simbolo, il disco dorato di Venere.
- **📟 Radio, rete libera:** cambiando Sorgente, o con il nuovo «Disconnetti», EMELab lascia subito la rete dell'IC-9700 agli altri programmi. La sorgente predefinita è «Solo WSJT-X»: se usavi la rete, sceglila di nuovo una volta (indirizzo, utente e password sono ancora lì).
- **📻 Nuove versioni di WSJT-X:** quando apri EMELab ti dice se è uscita una versione più nuova di quella installata, beta comprese, con il link all'installer.
- **🛠️ Corretto:** ogni tanto un clic veniva eseguito due volte, e la pagina Tracking poteva scollegarsi dopo qualche minuto.

### 🇬🇧 What's new
- **🎯 Tracking on one screen:** new AZ and EL dials, side by side and the same size, with the dish drawn inside; large position and target, protections one per line (the one that trips turns red), aligned buttons, labels that stay still while the numbers change. For the motors only the current is left.
- **👁 Where you look:** in AZIMUTH, «Up» turns the drawing to the direction you face in front of the screen (facing south, south is at the top). Only the drawing turns: numbers, limits, offset and commands stay the same.
- **🎮 Apply offset:** moves the offset into the zero of the Controller encoders and sets it back to 0. The dish stops, stays where it is, and the tracking goes on by itself. Tested only with a simulated controller.
- **📡 Start radiometer:** if it does not start it tells you why: SDRconnect closed, stopped, or not sending the IQ data. EMELab leaves SDRconnect cleanly when it closes.
- **🖥️ Window:** EMELab opens again on the same monitor, in the same place, and full screen if it was. «Open in another window» is in the sidebar.
- **🟡 EVE:** new symbol, the golden disc of Venus.
- **📟 Radio, network free:** by changing Source, or with the new «Disconnect», EMELab lets other programs use the IC-9700's network at once. The default source is «WSJT-X only»: if you used the network, choose it again once (address, user and password are still there).
- **📻 New WSJT-X versions:** when you open EMELab it tells you if there is a version newer than the installed one, betas included, with the link to the installer.
- **🛠️ Fixed:** now and then a click was run twice, and the Tracking page could disconnect after some minutes.

## EMELab 0.2.7 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.7.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.7-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🎯 Pagina Tracking rifatta:** «Muovi a mano» in alto, grafici di errore e passaggio più grandi, corrente dei motori, tensione e temperatura nei riquadri AZ ed EL.
- **🌙 Centra col rumore dentro Tracking:** mappa, mesh o croce sul rumore di Luna o Sole, poi la correzione, sempre e solo quando premi tu. Un clic sulla mappa la apre grande. Lo STOP interrompe subito anche mappa e croce, e la parabola resta dov'è.
- **📐 Ritardo in azimut:** il piccolo ritardo fisso durante l'inseguimento viene compensato da solo, al massimo di 0,05° e senza toccare i parametri del Controller. Provato solo con un Controller simulato.
- **🔌 Porta COM sempre libera:** se EMELab si chiude, anche per un blocco, ferma la parabola e lascia la porta. Riaprendolo ti colleghi al primo colpo.
- **🗗 Più monitor:** «Apri in un'altra finestra» mette ogni scheda in una finestra sua, su un altro monitor. STOP in ogni finestra, posizioni ricordate al riavvio.
- **🧹 DriverDish tolto:** EMELab legge e muove la parabola da solo. Resta soltanto «Importa da DriverDish» in Encoder e assi.
- **🛠️ Corretto:** le impostazioni potevano essere lette a metà mentre venivano salvate e far scattare uno STOP di protezione senza motivo.

### 🇬🇧 What's new
- **🎯 Tracking page redone:** «Move by hand» at the top, larger error and pass charts, motor current, voltage and temperature in the AZ and EL boxes.
- **🌙 Centre on the noise inside Tracking:** map, mesh or cross on the Moon or Sun noise, then the correction, always and only when you press. A click on the map opens it large. STOP also interrupts map and cross at once, and the dish stays where it is.
- **📐 Azimuth lag:** the small steady lag while tracking is compensated automatically, by 0.05° at most and without touching the controller parameters. Tested only with a simulated controller.
- **🔌 COM port always free:** if EMELab closes, even by a crash, it stops the dish and lets go of the port. Open it again and you connect at the first try.
- **🗗 Several monitors:** «Open in another window» puts any tab in its own window, on another monitor. STOP in every window, positions kept at the next start.
- **🧹 DriverDish removed:** EMELab reads and moves the dish by itself. Only «Import from DriverDish» stays, in Encoders and axes.
- **🛠️ Fixed:** the settings could be read half-written while being saved and trip a protection STOP for no reason.

## EMELab 0.2.6 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.6.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.6-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🔌 Corretto, porta COM della parabola occupata da EMELab stesso:** se una scheda nanoHam era impostata sulla stessa porta (per esempio COM6), il Tracking non riusciva a collegarsi e diceva di chiudere DriverDish. Ora quando premi «Collega» l'altra scheda lascia la porta da sola, EMELab te lo dice, e il resto continua a funzionare. Le porte le scegli solo tu: nessuna è più assegnata in automatico. Se la tiene un altro programma, EMELab elenca quelli aperti che possono usarla.
- **🎯 Tracking, ritocchi:** caselle RA/Dec e AZ/EL leggibili per intero, «Stella (coordinate RA/Dec)» tra i bersagli, «Distanza» al posto di «Errore» finché la parabola non insegue, finestra utile e grafico sempre del bersaglio scelto. Il registro scrive dove si trova la parabola allo STOP e dove si ferma. All'avvio del tracking il passo dell'offset torna a 0,01°.
- **📷 Correzioni di puntamento** (telecamera e centratura col rumore): passano solo dal nuovo Tracking, niente viene più mandato a DriverDish.
- **⚠️ Comando dei motori appena nato:** collegamento, passi a mano, STOP e un primo tracking sono riusciti su una parabola vera (24GHz, 2,4 m), ma le protezioni contro i guasti sono state provate solo con un Controller simulato. I motori partono sempre bloccati e si muovono solo dopo che li abiliti tu. Alla prima prova: collega in sola lettura e confronta AZ ed EL con la posizione vera, conferma i limiti, fai un movimento piccolo e prova lo STOP. Tieni a portata di mano l'interruttore che toglie corrente ai motori: con il cavo staccato lo STOP non può arrivare al Controller.
- **🎯 Tracking, EMELab comanda direttamente la parabola:** si collega alla scheda ControllerDish (USB/seriale o rete) senza DriverDish, che va chiuso perché usa la stessa porta COM. Bersagli Luna, Sole, Venere, Tau A, Cas A, Cyg A, RA/Dec e AZ/EL a mano; parcheggio, posizione vento, spostamenti a passi, errore di tracking e fascio in scala.
- **🛑 STOP e protezioni:** un grande pulsante rosso toglie subito il comando. I motori si bloccano anche da soli se si perde il collegamento, l'encoder salta o resta fermo, la parabola va dalla parte sbagliata o si muove senza richiesta, scatta un finecorsa, o il PC va in sospensione. Ripartono solo quando li riabiliti tu.
- **📐 Limiti AZ ed EL:** li fissi tu (elevazione mai oltre 90°), EMELab li scrive anche nel Controller dopo averne salvato una copia e non manda mai la parabola fuori. La finestra utile mostra per 7 giorni quando il bersaglio sta dentro i limiti.
- **🧭 Encoder e assi:** lettura dal vivo degli encoder, taratura dello zero, limiti, parcheggio e velocità, con copia di sicurezza, scrittura e rilettura di controllo.
- **🛒 Mercato componenti:** 9 prodotti nuovi.

### 🇬🇧 What's new
- **🔌 Fixed, the dish COM port held by EMELab itself:** when a nanoHam board was set to the same port (COM6 for example), Tracking could not connect and asked to close DriverDish. Now when you press «Connect» the other tab lets go of the port by itself, EMELab tells you, and everything else goes on working. You alone choose the ports: none is assigned automatically any more. If another program holds it, EMELab lists the open ones that may be using it.
- **🎯 Tracking, touches:** RA/Dec and AZ/EL boxes fully readable, «Star (RA/Dec coordinates)» among the targets, «Distance» instead of «Error» until the dish tracks, useful window and chart always of the chosen target. The log records where the dish is at STOP and where it comes to rest. When tracking starts the offset step goes back to 0.01°.
- **📷 Pointing corrections** (camera and noise centring): they go only through the new Tracking, nothing is sent to DriverDish any more.
- **⚠️ Motor control is brand new:** connection, steps by hand, STOP and a first tracking worked on a real dish (24GHz, 2.4 m), but the protections against faults have only been tested with a simulated controller. The motors always start locked and move only after you enable them. First try: connect read-only and compare AZ and EL with the real position, confirm the limits, make a small move and try STOP. Keep the switch that cuts power to the motors within reach: with the cable unplugged STOP cannot reach the controller.
- **🎯 Tracking, EMELab drives the dish directly:** it connects to the ControllerDish board (USB/serial or network) without DriverDish, which must be closed because it uses the same COM port. Targets Moon, Sun, Venus, Tau A, Cas A, Cyg A, RA/Dec and AZ/EL by hand; parking, wind position, step moves, tracking error and beam to scale.
- **🛑 STOP and protections:** a large red button removes control at once. The motors also lock by themselves if the link is lost, the encoder jumps or stalls, the dish goes the wrong way or moves unasked, a limit switch trips, or the PC goes to sleep. They restart only when you enable them again.
- **📐 AZ and EL limits:** you set them (elevation never above 90°), EMELab also writes them to the controller after saving a copy and never sends the dish outside. The useful window shows for 7 days when the target is inside the limits.
- **🧭 Encoders and axes:** live encoder reading, zero calibration, limits, parking and speeds, with backup, write and read-back check.
- **🛒 Components market:** 9 new products.

## EMELab 0.2.5 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.5.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.5-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **⚠️ Comando dei motori non ancora provato su una parabola vera:** finora è stato provato solo con un Controller simulato. I motori partono sempre bloccati e si muovono solo dopo che li abiliti tu. Prima prova: collega in sola lettura e confronta AZ ed EL con la posizione vera, conferma i limiti, fai un movimento piccolo e prova lo STOP. Tieni a portata di mano l'interruttore che toglie corrente ai motori: con il cavo staccato lo STOP non può arrivare al Controller.
- **🎯 Tracking, EMELab comanda direttamente la parabola:** si collega alla scheda ControllerDish (USB/seriale o rete) senza DriverDish, che va chiuso perché usa la stessa porta COM. Bersagli Luna, Sole, Venere, Tau A, Cas A, Cyg A, AR/Dec e AZ/EL a mano; parcheggio, posizione vento, spostamenti a passi, errore di tracking e fascio in scala.
- **🛑 STOP e protezioni:** un grande pulsante rosso toglie subito il comando. I motori si bloccano anche da soli se si perde il collegamento, l'encoder salta o resta fermo, la parabola va dalla parte sbagliata o si muove senza richiesta, scatta un finecorsa, o il PC va in sospensione. Ripartono solo quando li riabiliti tu.
- **📐 Limiti AZ ed EL:** li fissi tu (elevazione mai oltre 90°), EMELab li scrive anche nel Controller dopo averne salvato una copia e non manda mai la parabola fuori. La finestra utile mostra per 7 giorni quando il bersaglio sta dentro i limiti.
- **🧭 Encoder e assi:** lettura dal vivo degli encoder, taratura dello zero, limiti, parcheggio e velocità, con copia di sicurezza, scrittura e rilettura di controllo.
- **🛒 Mercato componenti:** 9 prodotti nuovi.

### 🇬🇧 What's new
- **⚠️ Motor control not yet tried on a real dish:** so far it has only been tested with a simulated controller. The motors always start locked and move only after you enable them. First try: connect read-only and compare AZ and EL with the real position, confirm the limits, make a small move and try STOP. Keep the switch that cuts power to the motors within reach: with the cable unplugged STOP cannot reach the controller.
- **🎯 Tracking, EMELab drives the dish directly:** it connects to the ControllerDish board (USB/serial or network) without DriverDish, which must be closed because it uses the same COM port. Targets Moon, Sun, Venus, Tau A, Cas A, Cyg A, RA/Dec and AZ/EL by hand; parking, wind position, step moves, tracking error and beam to scale.
- **🛑 STOP and protections:** a large red button removes control at once. The motors also lock by themselves if the link is lost, the encoder jumps or stalls, the dish goes the wrong way or moves unasked, a limit switch trips, or the PC goes to sleep. They restart only when you enable them again.
- **📐 AZ and EL limits:** you set them (elevation never above 90°), EMELab also writes them to the controller after saving a copy and never sends the dish outside. The useful window shows for 7 days when the target is inside the limits.
- **🧭 Encoders and axes:** live encoder reading, zero calibration, limits, parking and speeds, with backup, write and read-back check.
- **🛒 Components market:** 9 new products.

## EMELab 0.2.4 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.4.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.4-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **♀️ EVE, 🧪 test di stabilità del guadagno:** parabola ferma sul cielo freddo (inseguimento OFF) per 30, 60 o 120 minuti mentre l'RSP1A registra. EMELab taglia la registrazione in pezzi lunghi come una scansione in deriva e li analizza come scansioni vere: dove non c'è niente, quello che resta è l'errore di una scansione con la deriva del guadagno compresa. Mostra la deviazione di Allan confrontata col solo rumore, la deriva in mdB/min e quante scansioni (e ore) servono per 5σ su Venere, Tau A, Cas A e Cyg A. La parabola non si muove mai da sola.
- **♀️ EVE, banda dell'RSP1A e spurie:** la larghezza di banda si sceglie anche nella scheda EVE (la stessa di Sun/Moon Noise) con il rumore atteso per lettura e per scansione. «Maschera fissa sulle spurie»: le righe fisse sono tolte una volta all'inizio di ogni scansione e la banda non cambia più. Avvisi se una spuria compare o cambia ampiezza durante la scansione (l'unico caso che falsa la misura), se c'è una riga forte che può far comprimere l'RSP1A, se c'è sovraccarico o il guadagno cambia.
- **♀️ Nuova scheda EVE · Venus Noise:** Venere adesso o nella data che scegli, con la mappa radar Magellan che ruota col pianeta, distanza, diametro, distanza dal Sole e rumore atteso per banda con la tua parabola. Calendario dei prossimi anni con le finestre migliori (la prossima: maggio e giugno 2028).
- **♀️ EVE, Venere in scala nei fasci:** Venere disegnata in scala dentro i cerchi HPBW di ogni banda, con la Luna per confronto, zoom a pulsanti fino a ×16.
- **♀️ EVE, misura con scansioni in deriva (RSP1A):** EMELab ti dice dove parcheggiare la parabola (tracking spento), registra il passaggio, stima il segnale e somma le scansioni. Prova generale sulla Luna, Tau A, Cas A e Cyg A con la stessa procedura. La parabola si muove solo quando premi tu.
- **❄️ Sun/Moon Noise, Cold Sky:** quarta scelta con il punto di cielo freddo suggerito alla stessa elevazione della Luna, lontano da Sole, Luna e piano galattico, e avvisi se il punto scelto è caldo.
- **☀️ Sole visto da SDO** (AIA 193 Å per primo, poi 131, 304, 171, magnetogramma, visibile) con i punti più caldi segnati con ▼; **⛰️ GND** con il profilo del terreno.
- **Pulsanti su tutti i grafici:** ◀ 🔍− 🔍+ ↺ ▶ sopra ogni grafico, la rotella del mouse non fa più zoom da nessuna parte. Volta celeste e Orizzonte: traccia di Sole e Luna continua (ultime 12 h più chiare).

### 🇬🇧 What's new
- **♀️ EVE, 🧪 gain-stability test:** dish parked on cold sky (tracking OFF) for 30, 60 or 120 minutes while the RSP1A records. EMELab cuts the record into pieces as long as one drift scan and analyses them as real scans: where there is nothing, what is left is the error of one scan with the gain drift included. It shows the Allan deviation against noise alone, the drift in mdB/min and how many scans (and hours) are needed for 5σ on Venus, Tau A, Cas A and Cyg A. The dish never moves by itself.
- **♀️ EVE, RSP1A bandwidth and spurs:** the bandwidth can be chosen in the EVE tab too (the same as Sun/Moon Noise) with the expected noise per reading and per scan. «Fixed spur mask»: fixed lines are removed once at the start of every scan and the band no longer changes. Warnings when a spur appears or changes amplitude during the scan (the only case that spoils the measurement), when a strong line may compress the RSP1A, on overload or a gain change.
- **♀️ New EVE · Venus Noise tab:** Venus now or on the date you pick, with the Magellan radar map turning with the planet, distance, diameter, distance from the Sun and expected noise per band with your dish. Calendar of the coming years with the best windows (next one: May and June 2028).
- **♀️ EVE, Venus to scale in the beams:** Venus drawn to scale inside the HPBW circles of each band, with the Moon for comparison, button zoom up to ×16.
- **♀️ EVE, measurement with drift scans (RSP1A):** EMELab tells you where to park the dish (tracking off), records the pass, estimates the signal and adds up the scans. Rehearsal on the Moon, Tau A, Cas A and Cyg A with the same procedure. The dish only moves when you press.
- **❄️ Sun/Moon Noise, Cold Sky:** fourth choice with a suggested cold-sky point at the Moon's elevation, away from the Sun, Moon and galactic plane, and warnings when the chosen point is warm.
- **☀️ The Sun as seen by SDO** (AIA 193 Å first, then 131, 304, 171, magnetogram, visible) with the hottest spots marked ▼; **⛰️ GND** with the terrain profile.
- **Buttons on every chart:** ◀ 🔍− 🔍+ ↺ ▶ above each chart; the mouse wheel no longer zooms anywhere. Sky dome and Horizon: continuous Sun and Moon path (last 12 h paler).

## EMELab 0.2.2 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.2.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.2-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **☀️ Sun/Moon Noise, scegli cosa misuri:** in alto ☀️ Sun Noise, 🌙 Moon Noise o ⛰️ GND Noise; la scheda mostra solo quello che serve a quella misura, con il registro delle ultime misure di quel tipo salvate nel 📒 Diario misure.
- **🌡️ Mappa termica della Luna** (sotto 🌙 Moon Noise): per adesso o per la data e l'ora che scegli, quanto è calda ogni zona della Luna, in superficie (infrarosso) e a microonde per banda. Il Sole scalda la regolite e la Luna gira, quindi la zona più calda sta dopo il mezzogiorno lunare. Disco come lo vedi dalla stazione, tutta la Luna srotolata e andamento nel mese. Per ogni banda: di quanto il massimo del rumore è fuori centro e quanta eco perdi (presunta). Modello tarato sulle misure Diviner di LRO e sulle misure del disco a 10–47 GHz.
- **🎯 Centratura col rumore lunare corretta per il lato caldo:** il massimo del rumore lunare non è il centro della Luna quando un lato è più caldo (con la 2,4 m: 0,01° a 10GHz, 0,03° a 24GHz, 0,1° a 47GHz). Dopo «Applica» e la verifica EMELab sposta ancora della correzione termica per puntare il centro del disco; si può escludere con una spunta e si muove solo quando premi.

### 🇬🇧 What's new
- **☀️ Sun/Moon Noise, choose what you measure:** at the top ☀️ Sun Noise, 🌙 Moon Noise or ⛰️ GND Noise; the tab shows only what that measurement needs, with the log of the last measurements of that kind saved in the 📒 Measurement diary.
- **🌡️ Heat map of the Moon** (under 🌙 Moon Noise): for now or for the date and time you pick, how warm each part of the Moon is, at the surface (infrared) and at microwaves per band. The Sun heats the regolith and the Moon turns, so the warmest zone is after lunar noon. Disc as seen from the station, the whole Moon unrolled and the trend over the month. For each band: how far the noise maximum is off centre and how much echo you lose (assumed). Model fitted to the LRO Diviner measurements and to the 10–47 GHz disc measurements.
- **🎯 Moon-noise centring corrected for the warm side:** the Moon-noise maximum is not the centre of the Moon when one side is warmer (with a 2.4 m dish: 0.01° at 10GHz, 0.03° at 24GHz, 0.1° at 47GHz). After «Apply» and the check, EMELab moves by the further thermal correction to point at the centre of the disc; a tick box turns it off and the dish moves only when you press.

## EMELab 0.2.1 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.1.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2.1-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📟 Radio, l'audio dell'IC-9700 resta libero per WSJT-X:** lo scope audio (e anche CW e Q65 Lab) usa solo l'audio condiviso di Windows (MME, WASAPI, DirectSound), mai WDM-KS che prendeva la scheda e faceva dire a WSJT-X «Error in Sound Input». Lo scope lascia la scheda audio appena si cambia scheda.
- **📟 Radio, scope RF dalla radio in rete:** ora arriva davvero. EMELab scartava i pacchetti di rete più lunghi di 255 byte, e la radio manda lo scope proprio così. Se lo scope della radio è spento EMELab lo accende (e lo rispegne quando togli l'interruttore); se dopo 6 secondi non arriva niente dice perché invece di restare in attesa.
- **☀️ Sun/Moon Noise, 🎯 centra Sole e Luna col rumore:** mappa ±2°, mesh stretta, croce e verifica dopo la correzione, senza telecamera. La parabola si muove solo quando premi il pulsante.
- **🛒 Mercato componenti, ricerca del 13 dicembre:** 8 prodotti nuovi, tra cui ADPA1120 (driver/finale GaN 10GHz, 4,5 W in CW), CHA6224-98F (finale GaN 24GHz, 2 W), MAAL-FR1270 (LNA 24GHz, NF 1,7 dB) e PMA4-6263LN+ (LNA 6–26,5 GHz).

### 🇬🇧 What's new
- **📟 Radio, the IC-9700 audio stays free for WSJT-X:** the audio scope (and CW and Q65 Lab too) only uses Windows shared audio (MME, WASAPI, DirectSound), never WDM-KS, which took the sound card and made WSJT-X report «Error in Sound Input». The scope lets go of the sound card as soon as you change tab.
- **📟 Radio, RF scope from the radio over the network:** it now really arrives. EMELab threw away network packets longer than 255 bytes, and that is how the radio sends the scope. If the radio's scope is off EMELab switches it on (and off again when you untick the switch); if nothing arrives within 6 seconds it says why instead of waiting.
- **☀️ Sun/Moon Noise, 🎯 centre the Sun and Moon on their noise:** ±2° map, fine mesh, cross scan and a check after the correction, no camera needed. The dish only moves when you press the button.
- **🛒 Market Survey, research of 13 December:** 8 new products, including ADPA1120 (10GHz GaN driver/final, 4.5 W CW), CHA6224-98F (24GHz GaN final, 2 W), MAAL-FR1270 (24GHz LNA, NF 1.7 dB) and PMA4-6263LN+ (6–26.5 GHz LNA).

## EMELab 0.2 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.2.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.2-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **Nuova schermata di avvio** nello stile di FeedLab PRO: una parabola da 240 cm puntata sulla Luna, con il titolo EME**Lab** in bianco e oro e «avvio in corso…» mentre EMELab parte.
- **☀️ Sun/Moon Noise, calcolatore QE / SQE di W7PUA** (nella stessa scheda): dalle letture ⛰️ Terra − cielo e ☀️ Sole ricava temperatura e NF del ricevitore, G/T e guadagno dell'antenna, con il confronto con la configurazione in uso.
- **🛒 Mercato componenti, fornitori nuovi:** Mi-Wave (moduli in guida a 24, 47 e 76 GHz, anche LNA), Miller MMIC, e 20 produttori tra GaN/MMIC, moduli in guida e sistemi criogenici (AmpliTech, Sunpower CryoTel, Lake Shore…).
- **🛒 Mercato componenti, ricerca del 9 dicembre:** 7 prodotti nuovi. LNA ADL8143 (8–14 GHz, NF 1,0 dB), QPA2609 (7–14 GHz), ADL8141 (14–24 GHz), ADL8142 (23–31 GHz), MAAL-011111 (22–38 GHz); driver a 24 GHz CMD291P4 e TGA2521-SM (ultimo ordine entro il 31/12/2026).
- **🛒 Mercato componenti, ricerca del 6 dicembre:** 32 prodotti nuovi tra LNA e SSPA.

### 🇬🇧 What's new
- **New startup screen** in the FeedLab PRO style: a 240 cm dish aimed at the Moon, with the EME**Lab** title in white and gold and «starting…» while EMELab starts.
- **☀️ Sun/Moon Noise, W7PUA QE / SQE calculator** (in the same tab): from the ⛰️ Earth − sky and ☀️ Sun readings it works out receiver temperature and NF, antenna G/T and gain, compared with the setup in use.
- **🛒 Market Survey, new suppliers:** Mi-Wave (waveguide modules at 24, 47 and 76 GHz, LNAs too), Miller MMIC, and 20 makers of GaN/MMIC, waveguide modules and cryogenic systems (AmpliTech, Sunpower CryoTel, Lake Shore…).
- **🛒 Market Survey, research of 9 December:** 7 new products. LNAs ADL8143 (8–14 GHz, NF 1.0 dB), QPA2609 (7–14 GHz), ADL8141 (14–24 GHz), ADL8142 (23–31 GHz), MAAL-011111 (22–38 GHz); 24 GHz drivers CMD291P4 and TGA2521-SM (last order by 31/12/2026).
- **🛒 Market Survey, research of 6 December:** 32 new LNA and SSPA products.

## EMELab 0.1.34 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.34.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.34-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **Nuova scheda ⌨️ CW per il CW via EME** (da attivare nel menu delle schede): decodifica con **DeepCW** (il decoder di CWKey) dall'audio dell'IC-9700, cascata stretta (±100 Hz a 10GHz, ±250 Hz da 24GHz) e testo in diretta, con il **filtro EME «tono ricostruito»** che rende leggibili i segnali allargati dalla libration.
- **Keyer dell'IC-9700 con le macro da sked F1–F8** (+ Shift per la seconda fila: NIL, QRT, QSY, locatore, YES/NO), periodi T/R da 1, 2 o 2,5 minuti, 1° o 2° periodo, ripetizione fino alla fine del proprio periodo, 💡 macro suggerita da quello che arriva, testo libero, **Esc / ■ STOP** ferma subito.
- **Correzione Doppler verso la radio** con i modi di WSJT-X (CFOM, Full, Own Echo, On DX Echo, Call DX): si sceglie quello che usa il corrispondente, EMELab scrive RX e TX (split) ogni 2 s.
- **Sicurezza:** alla radio va qualcosa solo con «Comandi CW verso la radio» acceso (si spegne a ogni avvio) e solo da un tasto o un interruttore; la correzione Doppler è bloccata se WSJT-X ha il suo Doppler tracking acceso. Serve il collegamento diretto (rigctld, LAN o seriale) scelto nella scheda 📟 Radio.
- **Orizzonte:** la Luna e il Sole con il passaggio intero, senza il taglio alle 24 ore.
- **Schede:** segnaposto delle liste in italiano, niente banner rosso di SDRconnect fuori dalla sessione EME.

### 🇬🇧 What's new
- **New ⌨️ CW tab for CW via EME** (switch it on in the tab menu): decoding with **DeepCW** (the CWKey decoder) from the IC-9700 audio, narrow waterfall (±100 Hz at 10GHz, ±250 Hz from 24GHz) and live text, with the **EME «rebuilt tone» filter** that makes signals spread by libration readable.
- **IC-9700 keyer with the sked macros F1–F8** (+ Shift for the second row: NIL, QRT, QSY, locator, YES/NO), T/R periods of 1, 2 or 2.5 minutes, 1st or 2nd period, repeat until the end of one's own period, 💡 suggested macro from what is received, free text, **Esc / ■ STOP** stops at once.
- **Doppler correction to the radio** with the WSJT-X modes (CFOM, Full, Own Echo, On DX Echo, Call DX): pick what the correspondent uses, EMELab writes RX and TX (split) every 2 s.
- **Safety:** nothing goes to the radio unless «CW commands to the radio» is on (it switches off at every start) and only from a key or a switch; the Doppler correction is blocked while WSJT-X has its own Doppler tracking on. It needs the direct link (rigctld, LAN or serial) chosen in the 📟 Radio tab.
- **Horizon:** the Moon and the Sun with the whole pass, no longer cut at 24 hours.
- **Tabs:** list placeholders in Italian, no red SDRconnect banner outside the EME session.

## EMELab 0.1.33 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.33.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.33-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **nanoHam, niente più DEMO:** la scheda simulata non c'è più; una scheda salvata come DEMO resta senza porta (e quindi nascosta). Tolta anche la sorgente DEMO di ☀️ Sun/Moon Noise.
- **nanoHam, ON / OFF per ogni scheda** in cima a 🔴 Misure, sempre visibile: OFF = non letta, non registrata, non mostrata.
- **nanoHam, porta COM e «Accesa» valgono subito**, senza premere «Salva e manda alla NanoHam».
- **nanoHam a 76GHz e 134GHz:** le schede delle cinque bande, quelle nuove partono su OFF.

### 🇬🇧 What's new
- **nanoHam, no more DEMO:** the simulated board is gone; a board saved as DEMO is left without port (and so hidden). The DEMO source of ☀️ Sun/Moon Noise is gone too.
- **nanoHam, ON / OFF for each board** at the top of 🔴 Measurements, always visible: OFF = not read, not logged, not shown.
- **nanoHam, COM port and «On» take effect at once**, without pressing «Save and send to the NanoHam».
- **nanoHam at 76GHz and 134GHz:** boards for all five bands, the new ones start OFF.

## EMELab 0.1.32 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.32.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.32-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **nanoHam, «Nascondi le NanoHam non collegate»:** acceso di default in 🔴 Misure e 📈 Grafici. Si vedono solo le schede con i dati in arrivo; le altre (spente, senza porta, senza dati) non mostrano più la griglia vuota e restano in una riga «Nascoste: …».

### 🇬🇧 What's new
- **nanoHam, «Hide the NanoHams that are not connected»:** on by default in 🔴 Measurements and 📈 Charts. Only the boards with data arriving are shown; the others (off, without port, without data) no longer show an empty grid and stay on one «Hidden: …» line.

## EMELab 0.1.31 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.31.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.31-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **nanoHam con nanoHam Console 0.6.5:** fibra ottica, Wi-Fi o fibra e Wi-Fi (LINK OPTICAL / LINK Wi-Fi / LINK OPTICAL + Wi-Fi); porta COM del cavo della fibra trovata da sola, 115200 fisso; Wi-Fi con ricerca reti e segnale, «Salva e manda alla NanoHam»; se la fibra tace legge il Wi-Fi da solo; S/N e nome scritto nella scheda; uscite Out1 e Out2 con i pulsanti; allarmi spenti all'avvio finché non arrivano dati; grafici a linee, gradini, punti, area o barre con ⚙ per ogni grafico; colore ed etichetta per canale; nuova pagina 🔎 Analisi dei log CSV, tutta sul PC.
- **☀️ Sun/Moon Noise (nuova scheda):** radiometro di rumore del Sole e della Luna con l'RSP1A sulla media frequenza a 144 MHz.
- **🔴 Live:** la spia di SDRconnect nel watchdog (aperto, collegato, IQ in arrivo).
- **📚 Libreria Componenti:** nuovo nome della scheda dei tuoi componenti (in inglese Device Library).
- **🛒 Mercato componenti:** aggiornata la ricerca di mercato.

### 🇬🇧 What's new
- **nanoHam with nanoHam Console 0.6.5:** optical fiber, Wi-Fi or fiber and Wi-Fi (LINK OPTICAL / LINK Wi-Fi / LINK OPTICAL + Wi-Fi); COM port of the fiber cable found by itself, 115200 fixed; Wi-Fi with network search and signal, «Save and send to the NanoHam»; a silent fiber switches to the Wi-Fi by itself; S/N and the name saved in the board; Out1 and Out2 outputs with buttons; alarms off at start-up until data arrive; charts as lines, steps, points, area or bars with a ⚙ for each chart; colour and label per channel; new 🔎 Analysis page for the CSV logs, all on the PC.
- **☀️ Sun/Moon Noise (new tab):** Sun and Moon noise radiometer with the RSP1A on the 144 MHz IF.
- **🔴 Live:** SDRconnect light in the watchdog (open, connected, IQ arriving).
- **📚 Device Library:** new name of the tab with your own components.
- **🛒 Market Survey:** market research updated.

## EMELab 0.1.30 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.30.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.30-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🗓️ Pianificatore:** nelle finestre ci sono anche il Dpol, la perdita di polarizzazione e pioggia e nubi dai due lati.
- **📡 Log QSO, rapporto di fine sessione EME:** il riepilogo della sessione, confrontato con la sessione prima.
- **📡 Log QSO, «📤 Invia a LoTW e Club Log»:** un file ADIF con i soli QSO non ancora inviati.
- **💾 Backup automatico** a fine sessione EME e una volta alla settimana (pannello Backup e ripristino).
- **👥 Stazioni EME:** una casella di ricerca al posto delle tendine con tutti i nominativi.
- **Schede più rapide:** le stazioni vengono rilette solo quando cambiano.
- **Menu in italiano:** 🛒 Mercato componenti, 📚 I miei componenti, 🔧 Progetto catena; 🎯 Tracking resta Tracking.
- **🧭 Assistente:** tolto «Migliorare il setup», doppione di «Migliorare la catena».

### 🇬🇧 What's new
- **🗓️ Planner:** the windows also show Dpol, polarisation loss, and rain and clouds at both ends.
- **📡 QSO log, end-of-session EME report:** a summary of the session, compared with the previous one.
- **📡 QSO log, «📤 Send to LoTW and Club Log»:** an ADIF file with only the QSOs not yet sent.
- **💾 Automatic backup** at the end of each EME session and once a week (Backup and restore panel).
- **👥 EME stations:** a search box instead of the drop-downs with every callsign.
- **Faster tabs:** stations are read again only when they change.
- **Italian menu:** Italian tab names in the Italian interface; English names unchanged.
- **🧭 Assistant:** removed «Improve the setup», a duplicate of «Improve the chain».

## EMELab 0.1.29 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.29.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.29-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🌧️ Meteo e pioggia (nuova scheda):** le prossime ore lungo il percorso verso la Luna, da te e dal DX: attenuazione di ossigeno, vapore, nubi e pioggia (ITU-R P.676/P.838/P.840/P.618), rumore di cielo e segnale atteso in RX, TX e della tua eco, con le ore migliori di ogni finestra comune.
- **🌐 Dpol (nuova scheda):** mappa del mondo dello scarto di polarizzazione rispetto a te, nel tempo, con Faraday per banda.
- **📐 Errore di frequenza (nuova scheda):** l'errore di frequenza della tua stazione banda per banda.
- **💾 Backup e ripristino** (🗄️ Database e 🧭 Assistente): un solo archivio zip con tutti i dati, anche su chiavetta USB; il ripristino è verificato e fa prima una copia di sicurezza automatica.
- **🔧 Chain Design** (ex Laboratorio): stadi presi dal Device Catalogue, confronto A contro B e suggerimenti.
- **📚 My Device Catalogue** (nuova scheda): i tuoi componenti caricando il datasheet PDF.
- **🛒 Market Survey** (nuova scheda): ricerca settimanale di LNA e SSPA con avviso 🆕 per i prodotti nuovi.
- **📚 Letteratura** per banda nelle schede LNA e Potenza RF.
- **Bande 76 e 134GHz** in tutte le schede; ogni scheda parte dalla «Configurazione in uso».
- **Menu in alto su tre file:** si apre solo la scheda scelta, le pagine sono più veloci.
- **nanoHam:** i valori scelti si vedono anche nel Live.
- **Orizzonte** più stretto e chiaro, grafici trascinabili, ora UTC nella Volta celeste.
- **Traduzioni:** niente più parole italiane nell'interfaccia inglese.

### 🇬🇧 What's new
- **🌧️ Weather and rain (new tab):** the next hours along the path to the Moon, at your station and at the DX: attenuation of oxygen, water vapour, clouds and rain (ITU-R P.676/P.838/P.840/P.618), sky noise and expected signal in RX, TX and of your echo, with the best hours of each common window.
- **🌐 Dpol (new tab):** world map of the polarisation offset relative to you, over time, with Faraday per band.
- **📐 Frequency error (new tab):** your station's frequency error band by band.
- **💾 Backup and restore** (🗄️ Database and 🧭 Assistant): one zip archive with all the data, also on a USB stick; the restore is verified and first makes an automatic safety copy.
- **🔧 Chain Design** (formerly Lab): stages from the Device Catalogue, A versus B comparison and suggestions.
- **📚 My Device Catalogue** (new tab): your own components by loading the datasheet PDF.
- **🛒 Market Survey** (new tab): weekly search of LNAs and SSPAs with a 🆕 alert for new products.
- **📚 Literature** per band in the LNA and RF Power tabs.
- **76 and 134GHz bands** in every tab; every tab starts from the «Setup in use».
- **Top menu on three rows:** only the chosen tab opens, pages are faster.
- **nanoHam:** the chosen values are also shown in Live.
- **Horizon** narrower and clearer, draggable charts, UTC time in the Sky dome.
- **Translations:** no more Italian words in the English interface.

## EMELab 0.1.28 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.28.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.28-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **▶ Sessione EME:** gli avvisi a comparsa (WSJT-X, Ref Spec, GPSDO, BktTimeSync, DriverDish, Watchdog, telecamera) partono solo dopo «▶ Inizia sessione EME» nella scheda 🔴 Live o nella barra laterale, e si fermano con «■ Termina sessione». Fuori sessione restano solo in una riga nella barra laterale.

### 🇬🇧 What's new
- **▶ EME session:** the pop-up alerts (WSJT-X, Ref Spec, GPSDO, BktTimeSync, DriverDish, Watchdog, camera) start only after «▶ Start EME session» in the 🔴 Live tab or the sidebar, and stop with «■ End session». Outside a session they stay as one line in the sidebar.

## EMELab 0.1.27 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.27.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.27-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🔔 Avvisi a comparsa:** «Chiudi» e «Ho visto» chiudono subito l'avviso, e un avviso chiuso non torna più per un'assenza momentanea.
- Contiene anche tutto della 0.1.26: zoom con la rotella su tutti i grafici, il Sole nell'Orizzonte e le montagne colorate.

### 🇬🇧 What's new
- **🔔 Pop-up alerts:** «Close» and «Seen» close the alert at once, and a closed alert no longer comes back for a momentary dropout.
- Also includes everything from 0.1.26: mouse-wheel zoom on every chart, the Sun on the Horizon and coloured mountains.

## EMELab 0.1.26 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.26.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.26-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🔍 Zoom con la rotella su tutti i grafici:** doppio clic per tornare alla vista intera; lo zoom resta anche quando il grafico si aggiorna.
- **🏔️ Orizzonte, anche il Sole:** il percorso del Sole nelle prossime 24 ore sopra le montagne, con le ore locali e dove si trova adesso, e quando esce dalle montagne e quando entra dietro.
- **🏔️ Montagne colorate:** prati, boschi, roccia e neve secondo l'altezza delle cime, più chiare e azzurrine in lontananza come nella foschia vera.

### 🇬🇧 What's new
- **🔍 Mouse-wheel zoom on every chart:** double-click to go back to the full view; the zoom stays while the chart refreshes.
- **🏔️ Horizon, the Sun too:** the Sun's path over the mountains for the next 24 hours, with local hours and where it is now, and when it comes out of the mountains and goes behind them.
- **🏔️ Coloured mountains:** meadows, woods, rock and snow by the height of the peaks, paler and bluish far away like real haze.

## EMELab 0.1.25 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.25.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.25-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🌌 Volta celeste, cielo di giorno:** un celeste più chiaro su tutto il cielo; fuori dall'orizzonte libero un velo leggero invece del nero, e scritte scure leggibili sul cielo chiaro.
- **🌌 Volta celeste senza ricarica continua:** si aggiorna ogni 3 secondi solo mentre DriverDish traccia; altrimenti resta ferma. Lo sfondo si calcola una volta al minuto e lo zoom resta dov'è.
- **🕒 Giorno e ora con calendario e orologio:** al posto del cursore «Fra quante ore», il giorno con il calendario, l'ora da scrivere o scegliere, i pulsanti −60/−10/+10/+60 min e «Adesso».
- Icone nuove: 🔧 Laboratorio e ▷ LNA (il simbolo dell'amplificatore).
- Guida alle misure: la procedura «Ref Spec» (spettro di riferimento) di DL3WDG passo passo.

### 🇬🇧 What's new
- **🌌 Sky dome, daytime sky:** a lighter sky blue over the whole sky; outside the free horizon a light veil instead of black, and dark labels readable on the light sky.
- **🌌 Sky dome without constant reloading:** it refreshes every 3 seconds only while DriverDish is tracking; otherwise it stays still. The background is computed once a minute and the zoom stays where it is.
- **🕒 Day and time with calendar and clock:** instead of the «Hours from now» slider, the day with a calendar, the time to type or pick, the −60/−10/+10/+60 min buttons and «Now».
- New icons: 🔧 Laboratory and ▷ LNA (the amplifier symbol).
- Measurement guide: DL3WDG's «Ref Spec» (reference spectrum) procedure step by step.

## EMELab 0.1.24 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.24.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.24-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🌌 Volta celeste in tempo reale col tracking:** quando DriverDish (EA3HMJ) traccia, la volta segue la posizione vera della parabola (solo lettura) e si aggiorna ogni 3 secondi. «Punto verso» si sceglie da solo dal corpo tracciato e un riquadro avvisa subito se c'è un oggetto rumoroso vicino al fascio.
- **✍️ Simulazione AZ/EL a mano:** metti azimut, elevazione, giorno e ora e vedi cosa vede la parabola in quel momento. Con la parabola puntata, sotto ci sono i gradi ogni 15° al posto dei punti cardinali.
- **☀️ Giorno e notte:** la volta si schiarisce di giorno e si scurisce di notte secondo l'altezza vera del Sole, con l'alba e il tramonto graduali.
- **🏔️ Orizzonte:** ascisse in gradi AZ con griglia ogni 15°, terreno Copernicus DEM (≈30 m vicino, ≈90 m lontano; circa 30 MB una volta sola) e i nomi delle cime di OpenStreetMap sopra lo skyline, solo quelle che si vedono davvero.
- Barra delle schede su due righe e scelta delle schede senza ricaricare la pagina; nuova icona per nanoHam.

### 🇬🇧 What's new
- **🌌 Sky dome live with tracking:** while DriverDish (EA3HMJ) is tracking, the dome follows the real dish position (read-only) and refreshes every 3 seconds. «Pointing at» is chosen from the tracked body and a box warns at once when a noisy object is near the beam.
- **✍️ AZ/EL simulation by hand:** enter azimuth, elevation, day and time and see what the dish sees at that moment. With the dish pointed, the axis shows degrees every 15° instead of compass points.
- **☀️ Day and night:** the dome brightens by day and darkens at night following the real Sun elevation, with gradual dawn and dusk.
- **🏔️ Horizon:** AZ degrees on the x-axis with a 15° grid, Copernicus DEM terrain (≈30 m near, ≈90 m far; about 30 MB once) and OpenStreetMap peak names over the skyline, only for the peaks you really see.
- Tab bar on two rows and tab choice without reloading the page; new nanoHam icon.

## EMELab 0.1.23 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.23.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.23-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🏔️ Orizzonte, nuova scheda:** lo skyline delle montagne calcolato dal terreno SRTM (≈30 m) fino a 60 km, con curvatura terrestre e rifrazione radio. La Luna delle prossime 24 ore sopra il profilo, i minuti persi dietro le montagne per ogni passaggio, l'orizzonte del DX e le finestre comuni con i due terreni. Un pulsante lo salva come orizzonte libero di EMELab (o lo unisce al tuo). Il terreno si scarica una volta sola (circa 3 MB).
- **🌌 Volta celeste, nuova scheda:** il cielo come in un planetario, con Sole, Luna, pianeti, radiosorgenti, Via Lattea, stelle e **buchi neri** (Sgr A*, M87*, Cen A, 3C 273, 3C 279, Cyg X-1, V404 Cyg, GRS 1915+105). Quando punti Luna o Sole: chi è vicino al fascio e quanti kelvin aggiunge con la tua parabola, e i passaggi vicini dei prossimi 30 giorni.
- Idee da YAEC di Costantino IC8TEM.

### 🇬🇧 What's new
- **🏔️ Horizon, new tab:** the mountain skyline computed from SRTM terrain (≈30 m) out to 60 km, with Earth curvature and radio refraction. The Moon of the next 24 hours over it, the minutes lost behind the mountains for each pass, the DX horizon and the common windows with both terrains. A button saves it as EMELab's free horizon (or merges it with yours). The terrain is downloaded once (about 3 MB).
- **🌌 Sky dome, new tab:** the sky as in a planetarium, with Sun, Moon, planets, radio sources, Milky Way, stars and **black holes** (Sgr A*, M87*, Cen A, 3C 273, 3C 279, Cyg X-1, V404 Cyg, GRS 1915+105). When you point at the Moon or the Sun: what is near the beam and how many kelvin it adds with your dish, and the close passes of the next 30 days.
- Ideas from YAEC by Costantino IC8TEM.

## EMELab 0.1.22 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.22.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.22-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📟 Radio via Ethernet:** nuova sorgente «Ethernet» con il protocollo di rete Icom (Network Control). EMELab legge tutte le impostazioni dell'IC-9700 in rete mentre WSJT-X resta sulla USB (CAT e audio). Inserisci IP, utente e password di rete nella scheda: la password resta solo su questo PC.
- **Scope RF e waterfall veri della radio:** con l'interruttore «Scope RF dalla radio» lo spectrum scope arriva dalla radio stessa (span, modo CENTER/FIX, linea rossa sulla frequenza), con le frequenze RF del transverter.
- La radio accetta un solo programma in rete alla volta: chiudi RS-BA1 o wfview.

### 🇬🇧 What's new
- **📟 Radio over Ethernet:** new «Ethernet» source with Icom's network protocol (Network Control). EMELab reads every IC-9700 setting over the LAN while WSJT-X stays on USB (CAT and audio). Enter IP, network user and password in the tab: the password stays only on this PC.
- **The radio's real RF scope and waterfall:** with the «RF scope from the radio» switch the spectrum scope comes from the radio itself (span, CENTER/FIX mode, red line on the frequency), with the transverter's RF frequencies.
- The radio accepts one network program at a time: close RS-BA1 or wfview.

## EMELab 0.1.21 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.21.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.21-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📟 Radio, nuovo pannello:** livelli a cursore, tasti delle funzioni con la spia, display come quello dell'IC-9700 (solo MAIN, frequenza al Hz), banda del transverter, meter, transverter con IF e LO.
- **Spectrum scope e waterfall** dall'audio di ricezione della radio (USB Audio CODEC, condiviso con WSJT-X).
- Sotto la frequenza **NB, NR, SPLIT e filtro**, e la **frequenza di TX con il Doppler** dell'eco.
- **Corretto:** con rigctld NB, NR e le altre funzioni spente risultavano accese; ora OFF, e «n.d.» quando la radio non dà il valore.

### 🇬🇧 What's new
- **📟 Radio, new panel:** level sliders, function keys with their light, a display like the IC-9700's (MAIN only, frequency to the Hz), transverter band, meters, transverter with IF and LO.
- **Spectrum scope and waterfall** from the radio's receive audio (USB Audio CODEC, shared with WSJT-X).
- Under the frequency **NB, NR, SPLIT and filter**, and the **TX frequency with the echo Doppler**.
- **Fixed:** with rigctld NB, NR and the other functions showed ON while off; now OFF, and «n.d.» when the radio does not give the value.

## EMELab 0.1.20 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.20.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.20-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📟 Nuova scheda Radio:** il display dell'IC-9700 ridisegnato (MAIN e SUB, icone di stato, S-meter e Po, Po/SWR/ALC/COMP/Vd/Id) e tutte le impostazioni lette dalla radio. Lettura con rigctld condiviso con WSJT-X (pulsante «▶️ Avvia rigctld»), CI-V diretto o solo WSJT-X. Comandi verso la radio spenti di default: partono solo con l'interruttore acceso e un pulsante premuto.
- **🔁 Transverter:** offset IF → RF per MAIN e SUB (la radio resta a 144 MHz, EMELab mostra 10368, 24048, 47088); catalogo con Kuhne MKU 10 G5, MKU 24 G3 e MKU 47 G2.
- **🔌 Nuova scheda nanoHam:** misure dei setup 10GHz, 24GHz e 47GHz dalle schede nanoHam in fibra ottica (tensioni, temperature, PTT), stato di ogni link, grafici e log CSV; sola lettura.
- **🔊 LNA:** suggerimenti di nuovi chip e design e ricerca di mercato.

### 🇬🇧 What's new
- **📟 New Radio tab:** the IC-9700 display redrawn (MAIN and SUB, status icons, S-meter and Po, Po/SWR/ALC/COMP/Vd/Id) and every setting read from the radio. Reading through rigctld shared with WSJT-X («▶️ Start rigctld» button), direct CI-V or WSJT-X only. Commands to the radio are off by default: they are sent only with the switch on and a button pressed.
- **🔁 Transverters:** IF → RF offset for MAIN and SUB (the radio stays on 144 MHz, EMELab shows 10368, 24048, 47088); catalogue with Kuhne MKU 10 G5, MKU 24 G3 and MKU 47 G2.
- **🔌 New nanoHam tab:** measurements of the 10GHz, 24GHz and 47GHz setups from the nanoHam boards over optical fiber (voltages, temperatures, PTT), state of each link, graphs and CSV log; read-only.
- **🔊 LNA:** suggestions of new chips and designs, and a market survey.

## EMELab 0.1.19 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.19.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.19-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **⚡ SSPA a più stadi:** stadio pilota, divisore, moduli in parallelo e combinatore, con la catena in dBm, consumo dalla PAE o da Vd × Id e calore per modulo. Nuovo die **YPA47-4653C1** (46–53 GHz, 41.3 dBm): a 47 GHz compila da solo il pilota con 2 moduli in parallelo.
- **🌡️ Raffreddamento con catalogo:** schema cliccabile delle resistenze termiche (Tj → Rjc → flangia → pasta → dissipatore → aria o liquido); paste e pad comuni con la R calcolata sulla superficie di contatto; dissipatori, ventole, piastre, pompe, radiatori e chiller (VEVOR CW-3000) con i dati del datasheet; datasheet PDF e correzioni a mano salvati come ✅ e ripristinabili.
- **💧 Circuito ad acqua:** portata dal punto di lavoro della pompa o del chiller, pressione in ingresso e in uscita dalla piastra, temperatura del liquido; il calore del pilota sullo stesso raffreddamento e la sua temperatura di giunzione.
- **«Tj massima che accetti»** modificabile (parte da 125 °C) al posto di «obiettivo».
- **🧪 Q65 Lab:** correzioni dopo la prima prova (file registrati, 📻 Modo, tabella).

### 🇬🇧 What's new
- **⚡ Multi-stage SSPA:** driver stage, splitter, modules in parallel and combiner, with the chain in dBm, DC from the PAE or from Vd × Id and heat per module. New **YPA47-4653C1** die (46–53 GHz, 41.3 dBm): at 47 GHz it fills in the driver with 2 modules in parallel.
- **🌡️ Cooling with a catalogue:** clickable thermal resistance diagram (Tj → Rjc → flange → paste → heat sink → air or coolant); common pastes and pads with the R for the contact area; heat sinks, fans, cold plates, pumps, radiators and chillers (VEVOR CW-3000) with datasheet values; datasheet PDFs and hand corrections saved as ✅ and revertible.
- **💧 Water loop:** flow from the pump or chiller operating point, cold plate inlet and outlet pressure, coolant temperature; the driver's heat on the same cooling and its junction temperature.
- Editable **«Highest Tj you accept»** (starts at 125 °C) instead of «target».
- **🧪 Q65 Lab:** fixes after the first test (recorded files, 📻 Mode, table).

## EMELab 0.1.18 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.18.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.18-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **⚡ RF Power:** corretto il blocco della scheda all'apertura («TypeError: '>=' not supported between instances of 'str' and 'int'»). Se la scelta del dispositivo salvata non è valida, EMELab torna al dispositivo salvato per la banda o al primo del catalogo.

### 🇬🇧 What's new
- **⚡ RF Power:** fixed the tab crashing when opened («TypeError: '>=' not supported between instances of 'str' and 'int'»). When the stored device choice is not valid, EMELab goes back to the device saved for the band or to the first one in the catalogue.

## EMELab 0.1.17 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.17.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.17-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🧪 Q65 Lab (decoder sperimentale):** nuova scheda che ascolta lo stesso audio di WSJT-X (IC-9700 USB Audio CODEC, in condivisione) e decodifica ogni periodo con due decoder: Q65 Lab, con modello di spread a campana, smussatura adattiva e media lineare scelti dallo spread di librazione previsto, e lo stesso decoder con le regolazioni di WSJT-X. Una tabella confronta periodo per periodo cosa hanno preso Q65 Lab, «come WSJT-X» e il tuo WSJT-X (★ = solo Q65 Lab). WSJT-X e la radio non vengono mai toccati: niente CAT, sola lettura di WSJT-X.ini e dei messaggi UDP, decoder a priorità bassa.
- **🌊 Waterfall e spettro come la Wide Graph:** inizio, larghezza, N Avg, guadagno, zero, palette, Flatten e Ref Spec (il tuo refspec.dat), con i valori iniziali presi da WSJT-X.ini. In «Automatico» inquadra Rx ± F Tol e tutta la larghezza del sottomodo, regola i livelli sul rumore e segnala una possibile traccia nello spettro cumulativo.
- **📂 Seleziona wav:** sceglie i periodi salvati da WSJT-X (Save → Save all) o registrati da Q65 Lab, li ordina per giorno e ora e li decodifica con i due decoder; con ALL.TXT prende per ogni file modo, Rx e DX di quell'ora e mostra anche cosa aveva decodificato WSJT-X.
- Il decoder di Q65 Lab è il codice Q65 di WSJT-X v3.0.2 (K1JT e WSJT Development Group, GPLv3) con tre regolazioni; non è WSJT-X e non è approvato dai suoi autori. Sorgenti nella cartella `q65lab` dell'installazione.

### 🇬🇧 What's new
- **🧪 Q65 Lab (experimental decoder):** a new tab that listens to the same audio as WSJT-X (IC-9700 USB Audio CODEC, shared) and decodes every period with two decoders: Q65 Lab, with a bell-shaped spread model, adaptive smoothing and linear averaging chosen from the expected libration spread, and the same decoder with the WSJT-X settings. A table compares period by period what Q65 Lab, «as WSJT-X» and your WSJT-X decoded (★ = only Q65 Lab). WSJT-X and the radio are never touched: no CAT, read-only WSJT-X.ini and UDP messages, decoder at low priority.
- **🌊 Waterfall and spectrum like the Wide Graph:** start, width, N Avg, gain, zero, palette, Flatten and Ref Spec (your refspec.dat), starting from the values in WSJT-X.ini. In «Automatic» it frames Rx ± F Tol and the whole submode width, sets the levels from the noise and flags a possible trace in the cumulative spectrum.
- **📂 Select wav:** picks the periods saved by WSJT-X (Save → Save all) or recorded by Q65 Lab, sorts them by day and time and decodes them with both decoders; with ALL.TXT each file gets the mode, Rx and DX of that time and what WSJT-X decoded is shown too.
- The Q65 Lab decoder is the Q65 code of WSJT-X v3.0.2 (K1JT and the WSJT Development Group, GPLv3) with three adjustments; it is not WSJT-X and is not endorsed by its authors. Sources in the `q65lab` folder of the installation.

## EMELab 0.1.16 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.16.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.16-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🌕 Temperatura della Luna nelle misure di rumore lunare:** ogni misura mostra e salva la temperatura di brillanza della Luna nella banda in quel momento (modello Krotikov & Troitskii / Linsky 1973: cambia con la fase e cresce di più alle frequenze alte), l'intervallo nel mese e il rumore lunare nel fascio. Colonna «T Luna» nel diario e nel PDF, in arancione perché presunta.
- **📐 Ref Spec:** la procedura di DL3WDG nella scheda WSJT-X e un promemoria a ogni sessione finché lo spettro di riferimento non è rifatto.
- **📇 Stazioni EME:** parabole e potenze per banda dal logger HB9Q (CSV in `C:\Claude.ai\hb9q-stazioni.csv`, correzioni da spuntare).
- **🔥 Ampli:** raffreddamento passivo, ventilato o ad acqua, temperatura di giunzione nel ciclo Q65 (60/120 s) o in un QSO intero, margine, potenza e duty massimi, durata (MTBF) per tecnologia.
- **❄️ LNA raffreddato o criogenico:** Peltier, ghiaccio secco, azoto liquido o criocooler, e cosa cambia per ogni banda su NF, Tsys, G/T, rumore di Sole e Luna ed eco.

### 🇬🇧 What's new
- **🌕 Moon temperature in Moon noise measurements:** each measurement shows and stores the Moon's brightness temperature in the band at that moment (Krotikov & Troitskii / Linsky 1973 model: it follows the phase and swings more at higher frequencies), the range over the month and the Moon noise in the beam. «T Moon» column in the diary and the PDF, in orange because it is assumed.
- **📐 Ref Spec:** DL3WDG's procedure in the WSJT-X tab and a reminder every session until the reference spectrum is redone.
- **📇 EME stations:** dishes and power per band from the HB9Q logger (CSV in `C:\Claude.ai\hb9q-stazioni.csv`, corrections to tick).
- **🔥 Amplifier:** passive, fan or water cooling, junction temperature over a Q65 cycle (60/120 s) or a whole QSO, margin, max power and duty, life (MTBF) per technology.
- **❄️ Cooled or cryogenic LNA:** Peltier, dry ice, liquid nitrogen or cryocooler, and what changes on every band in NF, Tsys, G/T, Sun and Moon noise and echo.

## EMELab 0.1.15 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.15.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.15-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🔁 Modo Echo di WSJT-X** (scheda 📻 WSJT-X): EMELab legge `all_echo.txt`, divide le misure, prende il valore finale quando SNR e dBerr sono stabili e lo confronta con l'eco calcolata per la tua configurazione. Un clic la registra nel diario come misura d'eco.
- **📘 Consigli di DL3WDG** (scheda 📻 WSJT-X): controlla da WSJT-X.ini media, Auto Clear Avg, Deep, Single decode, Decode after EME delay, locator a 6 caratteri, Ref Spec con Flatten, DX Call e DX Grid per la decodifica AP. Sono solo note: niente pop-up, WSJT-X non viene toccato.
- **🤔 «Vedo il segnale ma non decodifica: perché?»**: le cause elencate da DL3WDG, con lo stato che EMELab sa verificare (orologio, GPSDO, Deep, Doppler).
- **💡 60D o 60E a 10 GHz:** nel Pianificatore e nella scheda WSJT-X una nota dice quanti dB guadagnerebbe l'altro sottomodo con lo spread del momento. Il modo della banda resta quello scelto da te.
- **📡 Log QSO:** nota sui rapporti a 700 Hz con 60E, che possono sembrare migliori del vero.
- **📚 Bibliografia:** la guida di Charlie Suckling DL3WDG «Using WSJT-X for Microwave EME (Q65 and Echo mode)», EME 2022.

### 🇬🇧 What's new
- **🔁 WSJT-X Echo mode** (📻 WSJT-X tab): EMELab reads `all_echo.txt`, splits the measurements, takes the final value once SNR and dBerr are stable and compares it with the echo computed for your configuration. One click saves it in the diary as an echo measurement.
- **📘 DL3WDG's advice** (📻 WSJT-X tab): checks in WSJT-X.ini averaging, Auto Clear Avg, Deep, Single decode, Decode after EME delay, the 6-character locator, Ref Spec with Flatten, DX Call and DX Grid for AP decoding. Notes only: no pop-up, WSJT-X is not touched.
- **🤔 «I see the signal but it does not decode: why?»**: the causes listed by DL3WDG, with the state EMELab can check (clock, GPSDO, Deep, Doppler).
- **💡 60D or 60E at 10 GHz:** in the Planner and the WSJT-X tab a note tells how many dB the other submode would gain with the current spread. The band keeps the mode you chose.
- **📡 QSO log:** note on reports at 700 Hz with 60E, which can look better than they are.
- **📚 Bibliography:** Charlie Suckling DL3WDG's guide «Using WSJT-X for Microwave EME (Q65 and Echo mode)», EME 2022.

## EMELab 0.1.14 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.14.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.14-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🔎 QRZ.com senza «database is locked»:** la ricerca di molti nominativi non si blocca più mentre WSJT-X e i watchdog scrivono nel database. EMELab aspetta il suo turno invece di fermarsi.
- **🔎 QRZ.com:** barra di avanzamento; un nominativo non trovato non ferma più gli altri e viene elencato alla fine.

### 🇬🇧 What's new
- **🔎 QRZ.com without «database is locked»:** looking up many callsigns no longer stops while WSJT-X and the watchdogs write to the database. EMELab waits its turn instead of giving up.
- **🔎 QRZ.com:** progress bar; a callsign not found no longer stops the others and is listed at the end.

## EMELab 0.1.13 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.13.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.13-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **Locator sempre in maiuscolo**, tutti e sei i caratteri (JN61PM), anche quelli già salvati.
- **🔴 Live:** l'ora locale delle stazioni è scritta senza «(Rome)», che sembrava una città: era solo il nome del fuso orario italiano.
- **🔴 Live:** il Controllo di WSJT-X è più compatto (Doppler CFOM, Split Rig…), così la pagina non scorre più. Il testo completo resta nel suggerimento e nella scheda 📻 WSJT-X.
- **📡 Log QSO:** utente e password di QRZ.com si possono salvare anche qui, nel riquadro «🔎 QTH, nome e cognome da QRZ.com».

### 🇬🇧 What's new
- **Locators always in capitals**, all six characters (JN61PM), the saved ones too.
- **🔴 Live:** the stations' local time no longer shows «(Rome)», which looked like a town: it was only the name of the Italian time zone.
- **🔴 Live:** the WSJT-X check is more compact (Doppler CFOM, Split Rig…), so the page no longer scrolls. The full text stays in the tooltip and in the 📻 WSJT-X tab.
- **📡 Log QSO:** the QRZ.com username and password can be saved here too, in the «🔎 QTH, name and surname from QRZ.com» box.

## EMELab 0.1.12 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.12.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.12-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **⏱️ Watchdog più reattivi:** BktTimeSync è controllato ogni 5 s in sottofondo e il GPSDO letto ogni 10 s. WSJT-X viene segnalato muto dopo 40 s e DriverDish si ricollega entro 5 s.
- **DriverDish** in TRACKING OFF ora è giallo, non più rosso.
- **📻 WSJT-X:** EMELab lo cambia solo quando premi «⚙️ Applica il preset»; altrimenti segnala soltanto le differenze.
- **🔴 Live su una sola schermata**, anche con le correzioni al rotore aperte. Orario UTC e frequenza (scritta come 24.048.160MHz) stanno sotto il Controllo di WSJT-X. I pulsanti degli spostamenti a mano sono sempre visibili su una riga e il registro si apre in un riquadro a comparsa.

### 🇬🇧 What's new
- **⏱️ Faster watchdogs:** BktTimeSync is checked every 5 s in the background and the GPSDO is read every 10 s. WSJT-X is flagged silent after 40 s and DriverDish reconnects within 5 s.
- **DriverDish** TRACKING OFF is now yellow, no longer red.
- **📻 WSJT-X:** EMELab changes it only when you press «⚙️ Apply the preset»; otherwise it only flags the differences.
- **🔴 Live fits one screen**, even with the rotor corrections open. The UTC clock and frequency (shown as 24.048.160MHz) sit under the WSJT-X check. The manual step buttons are always visible on one row and the log opens in a pop-over.

## EMELab 0.1.11 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.11.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.11-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🔴 Live:** c'è un interruttore per accendere e spegnere la telecamera accanto al titolo del riquadro. Un avviso chiaro dice quando la telecamera è in simulatore o su un'immagine da file.
- **☀️ Sole:** quando DriverDish insegue il Sole il riquadro si chiama «Sole dalla telecamera» e ricorda di usare il filtro solare.
- **🛰️ GPSDO:** viene letto ogni 20 s. Una perdita di aggancio tra due letture resta segnalata per 10 minuti.
- **DriverDish:** se rifiuta la connessione, il messaggio dice di accendere il suo server Telnet.
- **📻 WSJT-X:** il controllo mostra l'ora in cui WSJT-X.ini è stato salvato.

### 🇬🇧 What's new
- **🔴 Live:** a camera on/off switch sits next to the box title. A clear notice says when the camera is on the simulator or on an image file.
- **☀️ Sun:** when DriverDish follows the Sun the box is called «Sun from the camera» and reminds you to use the solar filter.
- **🛰️ GPSDO:** read every 20 s. A lock loss between two reads stays flagged for 10 minutes.
- **DriverDish:** if it refuses the connection, the message says to switch on its Telnet server.
- **📻 WSJT-X:** the check shows when WSJT-X.ini was saved.

## EMELab 0.1.10 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.10.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.10-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📈 Nuova misura: Y dal CSV di SDR Console** (modo Continuum). Le finestre di cielo freddo e di sorgente vengono proposte da sole e si possono regolare sul grafico.
- **🔧 Corretto un blocco:** le spunte delle schede (per esempio 🔴 Live) e i pulsanti «Chiudi» degli avvisi a volte non rispondevano, perché con molte schede Streamlit scollegava la sessione senza dirlo. Inoltre il watchdog della barra laterale non apre più la telecamera.
- **Schede predefinite:** Assistente, Live, Stazione, Luna, Log QSO e Pianificatore. Le altre si accendono da «Schede da mostrare e ordine» nell'Assistente. Sui PC già configurati le nuove schede predefinite si applicano una volta sola, poi resta la tua scelta.

### 🇬🇧 What's new
- **📈 New measurement: Y factor from the SDR Console CSV** (Continuum mode). The cold-sky and source windows are suggested automatically and can be adjusted on the plot.
- **🔧 Fixed a lock-up:** tab checkboxes (e.g. 🔴 Live) and the alerts' «Close» buttons sometimes did not respond, because with many tabs Streamlit silently dropped the session. The sidebar watchdog also no longer opens the camera.
- **Default tabs:** Assistant, Live, Station, Moon, QSO log and Planner. The others are switched on from «Tabs to show and order» in the Assistant. On PCs already set up the new defaults are applied once, then your choice is kept.

## EMELab 0.1.9 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.9.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.9-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`. L'installazione sostituisce tutti i file del programma, anche quelli modificati a mano; i tuoi dati e le impostazioni restano. / Installing replaces all program files, including hand-edited ones; your data and settings stay.

### 🇮🇹 Novità
- **🔴 Nuova scheda Live, tutta su una pagina:** c'è la telecamera sulla Luna con le correzioni manuali a DriverDish (al massimo ±0,5°), lo stato di DriverDish e i watchdog. Ci sono anche i riquadri delle due stazioni (ora locale, Luna, Dpol, meteo) con i valori comuni, l'orologio UTC con frequenza e modo di WSJT-X e i controlli di WSJT-X.
- **⚙️ Schede nell'Assistente:** lì scegli quali schede vedere e le sposti con ⬆️ ⬇️. Con un clic su un allarme si apre la scheda Live, o quella dell'allarme.
- **➕ Nuova misura compilata in automatico:** prende ora, AZ/EL, offset ed errore di puntamento da DriverDish (sola lettura), il meteo e la frequenza di WSJT-X. Il fattore Y si misura in due clic (cielo freddo → Sole/Luna/Terra).
- **🌙 Luna:** mappa della Luna com'è adesso dalla stazione, con fase, librazione e nomi di mari e crateri.
- **📻 Preset WSJT-X anche per 47 e 76 GHz:** tutti i campi si possono modificare e salvare per ogni banda, anche con WSJT-X scollegato.
- La scheda «⚡ Potenza» ora si chiama «⚡ RF Power».
- L'ora locale del DX è giusta anche dove manca il database dei fusi orari.

### 🇬🇧 What's new
- **🔴 New single-page Live tab:** it has the Moon camera with manual DriverDish corrections (at most ±0.5°), the DriverDish status and watchdogs. It also has panels for both stations (local time, Moon, Dpol, weather) with the shared values, a UTC clock with the WSJT-X frequency and mode, and the WSJT-X checks.
- **⚙️ Tabs in the Assistant:** there you pick which tabs to show and move them with ⬆️ ⬇️. Clicking an alert opens the Live tab, or the alert's own tab.
- **➕ New measurement filled in automatically:** it takes the time, AZ/EL, offsets and pointing error from DriverDish (read-only), the weather and the WSJT-X frequency. The Y factor takes two clicks (cold sky → Sun/Moon/Earth).
- **🌙 Moon:** a map of the Moon as it looks from your station right now, with phase, libration and the names of maria and craters.
- **📻 WSJT-X presets for 47 and 76 GHz too:** every field can be edited and saved per band, even with WSJT-X disconnected.
- The «⚡ Power» tab is now called «⚡ RF Power».
- The DX local time is right even where the time-zone database is missing.

## EMELab 0.1.8 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.8.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.8-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📷 Nuova scheda Telecamera Astronomica** (facoltativa, resta spenta finché non la abiliti): mostra la Luna dal vivo da una telecamera ZWO ASI, con griglia da 0,1°, centro della Luna e centro radio. Se vai fuori tracking scatta un allarme; la soglia viene suggerita dal fascio della parabola alla frequenza di WSJT-X. Una procedura guidata allinea la telecamera al fascio con il rumore del Sole.
- **📅 Pianificatore unico:** «Segnale e stazioni» ora sta dentro il Pianificatore. Configurazione, modo Q65 e stazione si scelgono una volta in alto, poi ci sono le sotto-schede Segnale, Finestre e Chi posso collegare. La giornata ogni 30 minuti mostra AZ/EL della Luna da te e dal DX, le ore locali e il meteo ai due capi.
- **🕒 Scheda WSJT-X:** controlla che BktTimeSync sia in esecuzione e misura lo scarto dell'orologio del PC dal server NTP, con avviso oltre ±0,5 s (solo lettura).

### 🇬🇧 What's new
- **📷 New Astronomical camera tab** (optional, it stays off until you enable it): shows the live Moon from a ZWO ASI camera, with a 0.1° grid, the Moon centre and the radio centre. An alarm goes off when you go out of tracking; the threshold is suggested from the dish beam at the WSJT-X frequency. A guided procedure aligns the camera with the beam using Sun noise.
- **📅 One Planner:** «Signal and stations» now lives inside the Planner. Setup, Q65 mode and station are chosen once at the top, then come the sub-tabs Signal, Windows and Who can I work. The day every 30 minutes shows Moon AZ/EL from both ends, local times and the weather at both sites.
- **🕒 WSJT-X tab:** checks that BktTimeSync is running and measures the PC clock offset from the NTP server, warning beyond ±0.5 s (read-only).

## EMELab 0.1.7 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.7.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.7-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🛰️ GPSDO:** la lettura del Leo Bodnar mini è corretta e provata su una stazione vera. Mostra il segnale GPS, l'aggancio del PLL e le perdite di segnale, la configurazione (frequenza di uscita, drive, divisori del PLL), poi i satelliti usati e il tipo di fix.
- **🎯 Tracking:** lo stato di DriverDish (EA3HMJ) si legge in tempo reale ed è confrontato con la Luna calcolata, con l'errore rispetto a HPBW. Se DriverDish smette di funzionare compare un avviso di allarme. EMELab si limita a leggere.
- **🌙 Nuova scheda Luna:** la Luna vista dalla stazione adesso, aggiornata ogni 30 s. Mostra posizione, distanza e perdita di percorso, Doppler e spread per banda, librazione, fase, sorgere/culminazione/tramonto e quando la Luna libera l'orizzonte. C'è anche il peggioramento rispetto al caso ideale, con prossimi perigeo/apogeo e il grafico polare del percorso di oggi.
- **📅 Pianificatore:** si apre da «Chi posso collegare» e mostra la probabilità di QSO, l'ora locale del DX, la Luna da entrambi i lati e l'orizzonte libero. I passaggi migliori sono in verde e un clic sulla riga apre il dettaglio ogni 30 minuti.

### 🇬🇧 What's new
- **🛰️ GPSDO:** the Leo Bodnar mini is now read correctly, tested on a real station. It shows the GPS signal, PLL lock and signal losses, its configuration (output frequency, drive, PLL dividers), then the satellites in use and the fix type.
- **🎯 Tracking:** DriverDish (EA3HMJ) status is read live and compared with the computed Moon, with the error against the HPBW. An alarm pop-up appears when DriverDish stops working. EMELab only reads.
- **🌙 New Moon tab:** the Moon as seen from the station right now, refreshed every 30 s. It shows position, distance and path loss, Doppler and spread per band, libration, phase, rise/transit/set and when the Moon clears the horizon. It also shows the loss against the ideal case, next perigee/apogee and a polar plot of today's track.
- **📅 Planner:** opens from «Who can I work» and shows the QSO probability, the DX local time, the Moon from both sides and the free horizon. The best passes are in green and a click on a row opens the 30-minute detail.

## EMELab 0.1.6 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.6.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.6-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📻 WSJT-X:** preset per banda con un pannello in tempo reale; controllo dei parametri del QSO con un avviso a comparsa (chiuso due volte non compare più). EMELab legge da `WSJT-X.ini` Doppler tracking, Split (preset «Rig»), Tx even/1st, Max Drift e Auto Seq. Nuova icona del satellite.
- **🛰️ Nuova scheda GPSDO:** catalogo con il rumore di fase riportato a 10, 24 e 47 GHz, stima della perdita in Q65, stima da un file WAV e lettura via USB dello stato di aggancio del Leo Bodnar mini.
- **ALL.TXT di WSJT-X seguito in tempo reale:** vista come in WSJT-X e statistiche degli ascolti da 10 GHz in su.
- **Stazioni EME:** solo stazioni EME da CALL3.TXT e ALL.TXT, conferma oltre 300 stazioni, «Svuota tutto e re-importa» vicino all'importazione, tabella più veloce con ricerca.
- **Log QSO:** azimut della Luna (tuo e del DX) e QTH, nome e cognome da QRZ.com.
- **Nomi delle schede:** Puntamento diventa «Tracking», Progettazione diventa «Laboratorio».
- **🆕 Avviso di nuova versione:** ora funziona per tutti, perché il repository è pubblico.

### 🇬🇧 What's new
- **📻 WSJT-X:** per-band presets with a live panel; QSO parameter check with a pop-up (closed twice, it does not come back). EMELab reads Doppler tracking, Split (preset «Rig»), Tx even/1st, Max Drift and Auto Seq from `WSJT-X.ini`. New satellite icon.
- **🛰️ New GPSDO tab:** catalogue with phase noise scaled to 10, 24 and 47 GHz, Q65 loss estimate, estimate from a WAV file and USB read of the Leo Bodnar mini lock state.
- **WSJT-X ALL.TXT followed live:** a WSJT-X-like view and statistics of what you heard from 10 GHz up.
- **EME Stations:** only EME stations from CALL3.TXT and ALL.TXT, confirmation above 300 stations, «Empty all and re-import» next to the import, faster table with search.
- **QSO log:** Moon azimuth (yours and the DX's) and QTH, name and surname from QRZ.com.
- **Tab names:** Pointing becomes «Tracking», Design becomes «Laboratory».
- **🆕 New-version notice:** now works for everyone, since the repository is public.

## EMELab 0.1.5 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.5.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.5-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🗺️ Mappa della Stazione:** si sceglie fra Mappa (OpenStreetMap), Terreno (OpenTopoMap) e Satellite, e la scelta resta ricordata. La griglia del locator ora è spenta di base e si accende a richiesta.
- **Quota:** se la posizione è salvata ma la quota è ancora 0, viene riempita da sola; c'è anche il pulsante «Quota dal punto», che dice chiaramente se il servizio non risponde.
- **📅 Pianificatore:** la stazione corrispondente si sceglie per nominativo dalle Stazioni EME (correzioni a mano comprese) e il locator viene preso da lì. Per un nominativo sconosciuto o senza locator lo scrivi a mano e puoi aggiungerlo alle Stazioni EME con un pulsante.

### 🇬🇧 What's new
- **🗺️ Station map:** choose between Map (OpenStreetMap), Terrain (OpenTopoMap) and Satellite; the choice is remembered. The locator grid is now off by default and can be switched on.
- **Height:** when the position is saved but the height is still 0 it is filled in by itself; there is also a «Height from the point» button that says plainly when the service does not answer.
- **📅 Planner:** the other station is chosen by callsign from the EME Stations (corrections by hand included) and its locator is taken from there. For an unknown callsign or one without a locator you type it by hand and can add it to the EME Stations with one button.

## EMELab 0.1.4 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.4.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.4-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📊 Statistiche QSO a colori:** ogni banda ha il suo colore (10 GHz blu, 24 GHz arancione, 47 GHz rosso, 76 GHz giallo, 134 GHz verde), istogrammi impilati da 10 GHz in su e interruttori colorati; gli stessi colori su mappe e PDF.
- **Bande in GHz ovunque:** «10GHz», «24GHz»… in tutte le schede, nei PDF e nel testo dello sked.
- **📻 WSJT-X:** il file `wsjtx_log.adi` viene trovato da solo (anche WSJT-X con nome della radio, WSJT-X Improved e JTDX); va bene anche la cartella o un percorso tra virgolette. Nuovo pulsante «Importa automaticamente i nuovi QSO da WSJT-X» con la spiegazione.
- **Log QSO:** la larghezza delle colonne scelta da te resta ricordata; con il log vuoto gli ID ripartono da 1.
- **Barra laterale:** i contatori di Misure e QSO si aggiornano subito dopo un'importazione (prima restavano a 0).

### 🇬🇧 What's new
- **📊 QSO statistics in colour:** each band has its own colour (10 GHz blue, 24 GHz orange, 47 GHz red, 76 GHz yellow, 134 GHz green), stacked histograms from 10 GHz up and coloured switches; the same colours on maps and PDFs.
- **Bands in GHz everywhere:** «10GHz», «24GHz»… in every tab, in the PDFs and in the sked text.
- **📻 WSJT-X:** the `wsjtx_log.adi` file is found by itself (also WSJT-X with the rig name, WSJT-X Improved and JTDX); the folder or a quoted path work too. New «Import new QSOs from WSJT-X automatically» button with an explanation.
- **QSO log:** the column widths you choose are remembered; with an empty log the IDs start again from 1.
- **Sidebar:** the Measurements and QSO counters update right after an import (they used to stay at 0).

## EMELab 0.1.3 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.3.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.3-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **📻 WSJT-X, QSO nel log da soli:** EMELab segue il file `wsjtx_log.adi` (oppure UDP) e registra ogni QSO che confermi in WSJT-X, solo EME da 10 GHz in su e senza doppioni. A ogni stato controlla modo, sottomodo e periodo T/R, banda, nominativo e locator: modo, sottomodo e T/R li corregge da solo (mai in trasmissione), il resto lo segnala.
- **Q65 per banda:** si usa il sottomodo standard della banda (Q65-60D a 10 GHz, Q65-60E da 24 GHz in su), modificabile e ricordato per ogni banda. Nel Log QSO il modo si legge come «Q65-60D» invece di «MFSK Q65»; il sottomodo presunto è in arancione con la legenda.
- **🗑️ Cancellare i dati importati:** nelle Stazioni EME per fonte, per stazione o tutto; nel Log QSO un'importazione ADIF o tutto il log, per reimportare da capo.
- **✏️ Correzioni a mano:** nelle Stazioni EME Locator, Nome e QTH si correggono nella tabella, antenna e potenza per banda nel riquadro dedicato; restano anche dopo una nuova importazione e si possono togliere.
- **🏠 Stazione:** mappa OpenStreetMap interattiva, con un clic si sceglie la posizione e la quota del terreno viene letta da sola.
- **🌡️ Stazione meteo:** il file dati viene trovato anche se non è nella radice del sito (link della pagina, frame, cartelle usuali, http e https).
- **📊 Statistiche QSO:** interruttori per banda, numeri e grafici seguono il filtro.
- **⚡ Catalogo dispositivi:** i valori si correggono a mano o si leggono dal datasheet PDF, segnati come verificati e ripristinabili.
- Celle vuote invece di «None» nelle tabelle.

### 🇬🇧 What's new
- **📻 WSJT-X, QSOs logged by themselves:** EMELab follows `wsjtx_log.adi` (or UDP) and logs every QSO you confirm in WSJT-X, EME from 10 GHz up only and without duplicates. On every status it checks mode, submode and T/R period, band, callsign and locator: mode, submode and T/R it corrects by itself (never while transmitting), the rest it reports.
- **Q65 per band:** the band's standard submode is used (Q65-60D at 10 GHz, Q65-60E from 24 GHz up), changeable and remembered for each band. In the QSO log the mode reads «Q65-60D» instead of «MFSK Q65»; an assumed submode is shown in orange with a legend.
- **🗑️ Delete imported data:** in EME Stations by source, by station or everything; in the QSO log one ADIF import or the whole log, to import again from scratch.
- **✏️ Corrections by hand:** in EME Stations, Locator, Name and QTH are corrected in the table, antenna and power per band in their own box; they stay after a new import and can be removed.
- **🏠 Station:** interactive OpenStreetMap map, one click sets the position and the ground height is read by itself.
- **🌡️ Weather station:** the data file is found even when it is not at the root of the site (page links, frames, usual folders, http and https).
- **📊 QSO statistics:** switches per band, figures and charts follow the filter.
- **⚡ Device catalogue:** values can be corrected by hand or read from the datasheet PDF, marked as verified and restorable.
- Empty cells instead of «None» in the tables.

## EMELab 0.1.2 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.2.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.2-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **🆕 Avviso di nuova versione** come in FeedLab: all'avvio il programma chiede a GitHub se c'è una versione più nuova e mostra le novità. C'è anche il pulsante «🔄 Controlla aggiornamenti» nella barra laterale.
- **🏠 Stazione:**
  - il locator aggiorna subito latitudine e longitudine (prima restavano a 0);
  - posizione esatta da Google Maps: clic destro sulla parabola, copia le coordinate e incollale (va bene anche il link); il programma calcola il locator preciso a 10 caratteri;
  - piccola mappa del mondo con la tua stazione e le stazioni EME dell'elenco, con zoom;
  - pulsante «🌡️ Prova la stazione meteo» per controllare subito l'indirizzo della tua stazione meteo personale.
- **⚡ Potenza:** per ogni banda scegli se hai un SSPA o un TWT e quale dispositivo (catalogo con i più comuni, per esempio Qorvo QPA1010 a 10 GHz e Siemens RW1136 modificato a 24 GHz); i suoi dati riempiono il calcolo e la scelta resta salvata.
- **Import ADIF:** entrano solo i QSO EME da 10 GHz in su; gli altri vengono contati e lasciati fuori.

### 🇬🇧 What's new
- **🆕 New-version notice** as in FeedLab: at start the program asks GitHub whether a newer version exists and shows what's new. There is also a «🔄 Check for updates» button in the sidebar.
- **🏠 Station:**
  - the locator now updates latitude and longitude at once (they used to stay at 0);
  - exact position from Google Maps: right-click on the dish, copy the coordinates and paste them (the link works too); the program works out the precise 10-character locator;
  - small world map with your station and the EME stations of the directory, with zoom;
  - «🌡️ Test the weather station» button to check the address of your personal weather station at once.
- **⚡ Power:** for each band choose whether you have an SSPA or a TWT and which device (catalogue of the common ones, e.g. Qorvo QPA1010 at 10 GHz and a modified Siemens RW1136 at 24 GHz); its data fill the calculation and the choice is saved.
- **ADIF import:** only EME QSOs from 10 GHz up are taken; the others are counted and left out.

## EMELab 0.1.1 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.1.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.1-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Novità
- **Interfaccia in italiano e in inglese:** si sceglie nella barra laterale.
- **📻 Collegamento con WSJT-X** (protocollo UDP):
  - riceve frequenza, modo e decodifiche;
  - registra nel Log QSO ogni QSO che confermi in WSJT-X, con tutte le condizioni di quel momento (Luna ai due capi, distanze, Doppler, spread, atmosfera, meteo);
  - colora in WSJT-X chi ti manca e chi hai già collegato;
  - imposta il sottomodo Q65 consigliato in base al mutual spread con il DX.
- **📜 Storico della stazione:** parabola, potenza e ricevitore per ogni banda e periodo. Il segnale atteso e la correzione appresa dai QSO usano il periodo giusto per ogni QSO, con la tabella della correzione periodo per periodo.
- **🎯 Puntamento:**
  - scansione del Sole (a croce o a deriva) adattata con il modello disco ⊗ fascio: larghezza del fascio vera, errore di puntamento e fattore Y, salvati nel diario;
  - modello di puntamento: zero AZ ed EL, inclinazione dell'asse, flessione, con il residuo rispetto a HPBW/10.
- **EA3HMJ Tracking Software Suite (DriverDish):**
  - importa le scansioni a deriva (DriftScan) e la mappa delle correzioni (corrections.txt);
  - legge posizione, offset e stato dell'antenna dal server telnet di DriverDish, solo in lettura.
- **Polarizzazione:** sfasamento spaziale (Dpol) e convenzione H/V per regione (orizzontale in Nord America, verticale altrove), modificabile per ogni stazione.

### 🇬🇧 What's new
- **Italian and English interface:** chosen in the sidebar.
- **📻 WSJT-X link** (UDP protocol):
  - receives frequency, mode and decodes;
  - logs every QSO you accept in WSJT-X with all the conditions of that moment (Moon at both ends, distances, Doppler, spread, atmosphere, weather);
  - colours in WSJT-X the stations you still need and the ones already worked;
  - sets the Q65 submode recommended for the mutual spread with the DX.
- **📜 Station history:** dish, power and receiver for each band and period. The expected signal and the correction learned from the QSOs use the right period for each QSO, with a table of the correction period by period.
- **🎯 Pointing:**
  - sun scan (cross or drift) fitted with the disc ⊗ beam model: true beamwidth, pointing error and Y-factor, saved in the diary;
  - pointing model: AZ and EL zero, axis tilt, sag, with the residual compared with HPBW/10.
- **EA3HMJ Tracking Software Suite (DriverDish):**
  - imports the drift scans (DriftScan) and the correction map (corrections.txt);
  - reads the dish position, offsets and status from DriverDish's telnet server, read-only.
- **Polarisation:** spatial offset (Dpol) and H/V convention by region (horizontal in North America, vertical elsewhere), editable for each station.

Requisiti / Requirements: Windows 10/11 64-bit.

---

## EMELab 0.1.0 BETA TEST per Windows / for Windows

**Installazione / Installation:** `EMELab-Setup-0.1.0.exe` (senza diritti di amministratore / no admin rights) oppure / or `EMELab-0.1.0-portable.zip` → `EMELab.bat`. Controllo del file scaricato / check the download: `SHA256SUMS.txt`.

### 🇮🇹 Prima versione di prova
EMELab è il laboratorio di misure, pianificazione e log EME da 10 a 134 GHz, compagno di FeedLab ma programma a sé. In questa versione l'interfaccia è solo in italiano.
- **🧭 Assistente all'avvio:** data e ora UTC, meteo da te, posizione e distanza della Luna, spread. Poi ti chiede che cosa vuoi fare: pianificare un QSO, migliorare la catena o il setup, capire i tuoi risultati.
- **Pianificazione:** il tuo orizzonte libero, le finestre di Luna con meteo, spread, distanza e Sole, la classifica di chi puoi collegare con la probabilità tecnica, lo sfasamento di polarizzazione (Dpol) e il testo dello sked.
- **Segnale atteso:** equazione radar bistatica con la distanza reale della Luna, i fasci delle due stazioni sulla Luna, l'atmosfera ai due capi e le soglie Q65 contro lo spread. Il modello si corregge con i rapporti dei tuoi QSO.
- **Log QSO:** registra ogni condizione del collegamento, importa ed esporta in ADIF per gli altri logger e stampa le etichette QSL.
- **Stazioni EME** da WSJT-X (CALL3.TXT, ALL.TXT) e dalla EME Directory di PA0PLY; QRZ.com con il tuo account, che resta sul tuo PC.
- **Misure:** diario delle misure (sole, Luna, terra, fuoco), analisi (G/T, efficienza, NF, puntamento) e stampa in PDF; flusso solare del giorno da NOAA con l'avviso sui brillamenti.
- **📈 Grafici e interpolazioni:** qualsiasi parametro dei QSO o delle misure contro qualsiasi altro.
- **Catena:** schede Puntamento, LNA, SSPA (con il dimensionamento del dissipatore), TWT e Progettazione, con il catalogo dei dispositivi a 10, 24 e 47 GHz e la lettura dei datasheet.
- **File di progetto di FeedLab:** EMELab legge parabola e feed senza ricalcolarli.
- **Schede a scelta:** mostri solo quelle che ti servono.
- Tutti i tuoi dati restano sul tuo PC.

### 🇬🇧 First test version
EMELab is the EME measurement, planning and log laboratory from 10 to 134 GHz, a companion of FeedLab but a program of its own. In this version the interface is in Italian only; English will follow.

Requisiti / Requirements: Windows 10/11 64-bit.
