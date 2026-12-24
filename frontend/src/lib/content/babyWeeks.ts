import type { BabyWeek } from "../types";

/*
 * General week-by-week pregnancy information for the mother portal.
 * Sizes are typical averages. This content must be reviewed by qualified
 * healthcare professionals before real-world use.
 */
const rows: [number, string, string, string, string, string, string][] = [
  [4, "poppy seed", "0.1 cm", "<1 g", "Your baby is a tiny ball of cells settling into the womb.", "You may not feel anything yet, or notice a missed period.", "Start taking folic acid every day if you have not already."],
  [5, "sesame seed", "0.2 cm", "<1 g", "The heart and brain are beginning to form.", "Tiredness and tender breasts are common.", "Book your first antenatal visit at your clinic."],
  [6, "lentil", "0.5 cm", "<1 g", "A tiny heartbeat has started.", "Morning sickness may begin — small, frequent meals can help.", "Keep drinking clean water through the day."],
  [7, "blueberry", "1 cm", "<1 g", "Little arm and leg buds are growing.", "You may need to pass urine more often.", "Rest when you can — your body is working hard."],
  [8, "raspberry", "1.6 cm", "1 g", "Fingers and toes are starting to form.", "Nausea and food dislikes are common.", "Ginger tea or dry crackers may ease nausea."],
  [9, "cherry", "2.3 cm", "2 g", "Baby can make small movements you cannot feel yet.", "Mood changes are normal — talk to someone you trust.", "Avoid alcohol and smoking completely."],
  [10, "strawberry", "3 cm", "4 g", "All the main organs are in place.", "Your waist may begin to thicken.", "Eat beans, eggs, fish and green vegetables for iron."],
  [11, "lime", "4 cm", "7 g", "Baby can open and close tiny fists.", "Nausea often begins to ease soon.", "Keep your clinic card with you at every visit."],
  [12, "plum", "5.4 cm", "14 g", "Reflexes are developing — baby may suck a thumb.", "Many women feel more energy from now.", "Ask your clinic about your first scan."],
  [13, "peach", "7 cm", "23 g", "Vocal cords are forming.", "Welcome to the second trimester!", "Gentle walking is good for you and baby."],
  [14, "lemon", "8.5 cm", "43 g", "Baby can make faces and stretch.", "Your appetite may come back.", "Choose fruit and groundnuts for healthy snacks."],
  [16, "avocado", "11.6 cm", "100 g", "Baby's eyes can move and sense light.", "You may soon feel tiny flutters.", "Sleep on your side when you can."],
  [18, "sweet potato", "14 cm", "190 g", "Baby can hear sounds — even your voice.", "Back ache can start — rest with your feet up.", "Talk and sing to your baby."],
  [20, "banana", "25 cm", "300 g", "Halfway there! Baby is swallowing and kicking.", "You may feel baby move more clearly.", "Ask about your mid-pregnancy scan."],
  [22, "papaya", "28 cm", "430 g", "Baby's sense of touch is growing.", "Your belly is growing fast.", "Wear comfortable shoes to protect your back."],
  [24, "corn cob", "30 cm", "600 g", "Baby's lungs are developing.", "You may notice stretch marks — they are normal.", "Keep going to every antenatal visit."],
  [26, "lettuce", "35 cm", "760 g", "Baby's eyes are starting to open.", "Sleep may become harder to find.", "A pillow between your knees can help you rest."],
  [28, "aubergine", "37 cm", "1 kg", "Baby can blink and dream.", "Third trimester begins — feel baby's movements each day.", "Learn your baby's usual pattern of movements."],
  [30, "cabbage", "40 cm", "1.3 kg", "Baby is gaining weight quickly.", "Shortness of breath is common.", "Pack a small bag for the hospital."],
  [32, "pineapple", "42 cm", "1.7 kg", "Baby is practising breathing and has fingernails now.", "You may feel heartburn and practice tightenings.", "Count your baby's kicks every day."],
  [34, "melon", "45 cm", "2.1 kg", "Baby's lungs are nearly ready.", "You may feel more tired again.", "Save your clinic and CareLine numbers in your phone."],
  [36, "papaya", "47 cm", "2.6 kg", "Baby is settling head-down for birth.", "Breathing may get easier as baby drops.", "Plan how you will get to hospital, day or night."],
  [38, "pumpkin", "49 cm", "3.1 kg", "Baby is ready to meet you soon.", "Watch for signs of labour.", "Keep your phone charged and nearby."],
  [40, "watermelon", "51 cm", "3.4 kg", "Your baby is fully grown and ready!", "Your due date has arrived — baby will come when ready.", "Go to hospital when contractions are regular or your waters break."],
];

/** "a mango", "an aubergine" */
export const aFruit = (fruit: string) => `${/^[aeiou]/.test(fruit) ? "an" : "a"} ${fruit}`;

export const babyWeeks: BabyWeek[] = rows.map(([week, fruit, length, weight, baby, mom, tip]) => ({ week, fruit, length, weight, baby, mom, tip }));

/** The entry for a week, or the closest earlier one. */
export function babyWeekFor(week: number): BabyWeek {
  return [...babyWeeks].reverse().find((w) => w.week <= week) ?? babyWeeks[0];
}
