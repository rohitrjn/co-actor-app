/** A list of verbs to look through, like the actors' thesaurus. Each is something you do to another person.
    Add your own: [Hinglish, हिन्दी, English]. The Hindi has to fit "usko ___", the English "I ___ you". */

export const VERBS = [
  ["Bring them closer", [
    ["manana", "मनाना", "coax"], ["lubhana", "लुभाना", "charm"], ["phuslana", "फुसलाना", "sweet-talk"], ["bulana", "बुलाना", "invite"],
    ["rijhana", "रिझाना", "woo"], ["patana", "पटाना", "win over"], ["hansana", "हँसाना", "amuse"], ["pukarna", "पुकारना", "call to"],
    ["pighlana", "पिघलाना", "melt"], ["baandhna", "बाँधना", "bind"]]],
  ["Look after them", [
    ["sambhalna", "सँभालना", "steady"], ["sehlana", "सहलाना", "soothe"], ["dilasa dena", "दिलासा देना", "console"], ["himmat dena", "हिम्मत देना", "encourage"],
    ["bachana", "बचाना", "protect"], ["dularna", "दुलारना", "pamper"], ["sarahna", "सराहना", "praise"], ["maaf karna", "माफ़ करना", "forgive"],
    ["bharosa dilana", "भरोसा दिलाना", "reassure"], ["izzat dena", "इज़्ज़त देना", "honour"]]],
  ["Push them away", [
    ["taalna", "टालना", "put off"], ["jhatakna", "झटकना", "shake off"], ["hatana", "हटाना", "push aside"], ["rokna", "रोकना", "stop"],
    ["chup karana", "चुप कराना", "silence"], ["thukrana", "ठुकराना", "reject"], ["bhagana", "भगाना", "drive away"], ["kaatna", "काटना", "cut off"],
    ["door rakhna", "दूर रखना", "keep out"], ["vida karna", "विदा करना", "send off"]]],
  ["Hide from them", [
    ["behlana", "बहलाना", "distract"], ["bhatkana", "भटकाना", "mislead"], ["ghumana", "घुमाना", "sidetrack"], ["chakma dena", "चकमा देना", "dodge"],
    ["banana", "बनाना", "fool"], ["uljhana", "उलझाना", "confuse"], ["atkana", "अटकाना", "stall"], ["thagna", "ठगना", "trick"]]],
  ["Find something out", [
    ["tatolna", "टटोलना", "probe"], ["parakhna", "परखना", "test"], ["kuredna", "कुरेदना", "needle"], ["pakadna", "पकड़ना", "catch out"],
    ["jaanchna", "जाँचना", "examine"], ["taulna", "तौलना", "weigh up"], ["taadna", "ताड़ना", "see through"]]],
  ["Make them see", [
    ["samjhana", "समझाना", "enlighten"], ["yaad dilana", "याद दिलाना", "remind"], ["yakeen dilana", "यक़ीन दिलाना", "convince"], ["jagana", "जगाना", "wake"],
    ["aaina dikhana", "आईना दिखाना", "confront"], ["tokna", "टोकना", "correct"], ["sikhana", "सिखाना", "teach"], ["chaunkana", "चौंकाना", "startle"],
    ["jhinjhodna", "झिंझोड़ना", "shake"]]],
  ["Get power over them", [
    ["gherna", "घेरना", "corner"], ["dabana", "दबाना", "crush"], ["darana", "डराना", "frighten"], ["dhamkana", "धमकाना", "threaten"],
    ["lalkarna", "ललकारना", "challenge"], ["chetana", "चेताना", "warn"], ["majboor karna", "मजबूर करना", "force"], ["phasana", "फँसाना", "trap"],
    ["uksana", "उकसाना", "provoke"], ["jhukana", "झुकाना", "tame"]]],
  ["Hurt them", [
    ["chidhana", "चिढ़ाना", "tease"], ["taana maarna", "ताना मारना", "taunt"], ["sharminda karna", "शर्मिंदा करना", "shame"], ["neecha dikhana", "नीचा दिखाना", "belittle"],
    ["daantna", "डाँटना", "scold"], ["koshna", "कोसना", "curse"], ["saza dena", "सज़ा देना", "punish"], ["jalana", "जलाना", "make jealous"],
    ["todna", "तोड़ना", "break"]]],
];

/** Words actors often write that nobody can do to another person. */
export const STATES = new Set(["sad", "angry", "happy", "upset", "cry", "think", "hesitate", "feel", "muse", "wonder", "worry", "be", "nervous", "hurt feelings", "scared", "calm", "love",
  "rona", "sochna", "hasna", "hansna", "darna", "ghabrana", "sharmana", "gussa", "dukhi", "udaas", "khush", "रोना", "सोचना", "हँसना", "डरना", "घबराना", "शर्माना", "गुस्सा", "दुखी", "उदास", "खुश"]);
export const isState = (verb) => {
  const text = verb.trim().toLowerCase().replace(/^(i|to) /, "");
  return STATES.has(text) || /\s(hona|होना)$/.test(text) || /^(be|am|feel) /.test(text);
};
