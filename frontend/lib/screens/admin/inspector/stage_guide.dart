import 'package:flutter/material.dart';

/// Written explanations for each stage page. The stage titles and one-line
/// descriptions come from the backend (GET /inspector/steps); these longer
/// texts explain what the backend code of that stage does and what to look at.
class StageGuide {
  const StageGuide({
    required this.icon,
    required this.short,
    required this.what,
    required this.how,
    required this.why,
    required this.watch,
  });

  final IconData icon;

  /// A two- or three-word label for the overview map.
  final String short;

  /// A plain-language paragraph: what happens here.
  final String what;

  /// The steps the backend takes, in order.
  final List<String> how;

  /// Why the stage exists (what it protects against).
  final String why;

  /// What to point at in the visuals below.
  final String watch;
}

const Map<String, StageGuide> stageGuides = {
  'receive': StageGuide(
    icon: Icons.move_to_inbox_outlined,
    short: 'Receive',
    what: 'The upload arrives exactly as the victim sent it. Before a single byte is stored, '
        'the server checks consent, the file type and that the content really is what the '
        'extension claims.',
    how: [
      'Consent must be explicit for every upload.',
      'The extension must be on the allow-list, and the size within the upload limit.',
      'Images are decoded and verified with Pillow, and the pixel count is capped.',
      'Documents and text files must carry the binary signature their extension promises.',
      'Any failed check refuses the upload, as the real endpoint does with a 4xx.',
    ],
    why: 'A renamed executable or a decompression bomb never reaches storage or the analysers.',
    watch: 'The hex dump shows the first 64 bytes: the "magic number" at the start is what the '
        'signature check reads.',
  ),
  'fingerprint': StageGuide(
    icon: Icons.fingerprint,
    short: 'Fingerprint',
    what: 'A SHA-256 fingerprint is taken of the exact uploaded bytes before anything else '
        'touches them. Every later step works on a byte-for-byte working copy, never on the '
        'original.',
    how: [
      'sha256_original = SHA-256 of the raw bytes.',
      'A working copy is made and hashed again: the two fingerprints must be equal.',
      'To show why this matters, one bit in the middle of the file is flipped and re-hashed.',
    ],
    why: 'Anyone can later prove a file is the same one that was received: if even one bit '
        'differs, the fingerprint is completely different (the avalanche effect).',
    watch: 'Compare the two hashes: the highlighted characters are the ones that changed after '
        'flipping a single bit.',
  ),
  'case': StageGuide(
    icon: Icons.folder_special_outlined,
    short: 'Case & key',
    what: 'Evidence belongs to a case. A new case gets a random salt, a public commitment and '
        'its own encryption key; adding to an existing case reuses them.',
    how: [
      'case_salt: 32 random bytes, kept secret. It blinds every Merkle leaf of the case.',
      'case_commitment = SHA-256(case_id bytes ‖ case_salt): the only identifier that goes on '
          'the blockchain.',
      'A random 256-bit data key (DEK) is created for the case and stored only in wrapped form, '
          'encrypted under the master key (KEK).',
      'The commitment is recomputed to prove the stored value is right.',
    ],
    why: 'The chain never learns the case id, and destroying the wrapped key later '
        '(crypto-shredding) makes every stored object unreadable.',
    watch: 'The key table: what is secret, what is public, and where each value lives.',
  ),
  'store': StageGuide(
    icon: Icons.lock_outline,
    short: 'Encrypt & store',
    what: 'The original and the working copy are encrypted with AES-256-GCM under the case key '
        'and only the ciphertext is written to the private IPFS node (or to local files in '
        'development).',
    how: [
      'A fresh 12-byte nonce is drawn for each object.',
      'The ciphertext is bound to the case commitment, the evidence id and its role through '
          'additional authenticated data (AAD), so blobs cannot be swapped.',
      'The stored blob is version ‖ nonce ‖ ciphertext ‖ 16-byte GCM tag.',
      'IPFS returns a content address (CID) for the ciphertext; it is pinned.',
      'Three custody events are written: INGEST, COPY and STORE.',
    ],
    why: 'Storage only ever sees ciphertext. The private IPFS swarm has no public peers, and the '
        'GCM tag detects any change to a stored blob.',
    watch: 'The coloured bar is the real layout of the stored blob; compare the first plaintext '
        'bytes with the first stored bytes.',
  ),
  'ocr': StageGuide(
    icon: Icons.text_snippet_outlined,
    short: 'Read text',
    what: 'Tesseract reads the text in the screenshot from the working copy. The text is stored '
        'encrypted, and the hash of that encrypted object enters the custody chain.',
    how: [
      'OCR runs on the working copy only.',
      'The extracted text is encrypted like every other object of the case.',
      'An OCR custody event links its output hash to the previous entry of this item\'s chain.',
    ],
    why: 'Later stages (classification, summary) can only use what was read here, and the '
        'ledger proves exactly which text they used.',
    watch: 'The text box is what the machine read: OCR errors here carry through to the labels.',
  ),
  'forensics': StageGuide(
    icon: Icons.image_search_outlined,
    short: 'Forensics',
    what: 'Two image checks run on the working copy: a perceptual hash (pHash) that links '
        'near-duplicates inside the case, and error level analysis (ELA) for JPEGs.',
    how: [
      'pHash: 256 bits built from the image\'s low-frequency structure. Resizing or '
          're-compressing changes only a few bits.',
      'Every other image in the case is compared by Hamming distance.',
      'ELA re-saves the JPEG and maps where the error level is uneven, a hint of editing.',
      'The ELA panel is stored encrypted; a FORENSICS custody event records the result.',
    ],
    why: 'Forwarded copies of the same screenshot are recognised, and edited regions can be '
        'flagged for a human to look at. ELA is a hint, never a verdict.',
    watch: 'Each square of the grid is one pHash bit. In the ELA panel, bright patches are areas '
        'that compress differently from the rest.',
  ),
  'classify': StageGuide(
    icon: Icons.label_outline,
    short: 'Classify',
    what: 'The classifier labels the text (for example Threat, Harassment, Hate speech or Not '
        'harmful). A separate rule-based detector looks for personal identifiers (doxxing).',
    how: [
      'The model returns a score for every label; the highest is the label.',
      'Below the confidence threshold the result is marked "needs human review".',
      'The doxxing detector reports only the KINDS of identifiers found (phone, CNIC, e-mail), '
          'never the values.',
      'A CLASSIFY custody event records the result.',
    ],
    why: 'Labels feed the severity rules and the report, so they must be traceable to a model '
        'version and a confidence, and doubtful cases go to a person.',
    watch: 'The red marker on the top bar is the low-confidence threshold.',
  ),
  'severity': StageGuide(
    icon: Icons.speed_outlined,
    short: 'Severity',
    what: 'Explainable rules (not a model) turn the case\'s labels and indicators into a level: '
        'Low, Medium, High or Critical.',
    how: [
      'Each item\'s label sets a base level (Harassment → Low, Hate speech → Medium, '
          'Threat → High).',
      'Aggravating factors, such as doxxing next to a threat, raise the level one step each.',
      'Low-confidence labels make the level provisional, with the level it could become.',
    ],
    why: 'Every level comes with its reasons, so a victim, a lawyer or the police can see why '
        'it was given.',
    watch: 'The rationale list is exactly what the rules found.',
  ),
  'merkle': StageGuide(
    icon: Icons.account_tree_outlined,
    short: 'Merkle tree',
    what: 'Every custody event of the case becomes a salted leaf of a Merkle tree. The single '
        'root at the top commits to all of them at once.',
    how: [
      'leaf = SHA-256(0x00 ‖ case_salt ‖ entry_hash), one per custody event.',
      'node = SHA-256(0x01 ‖ left ‖ right), paired left to right, level by level.',
      'An unpaired last node is promoted unchanged, never duplicated.',
      'A proof for one leaf is only the sibling hashes on its way to the root: O(log n).',
      'The new root is appended to the case\'s root history.',
    ],
    why: 'One 32-byte root is enough to anchor the whole case, and one item can be proven '
        'without revealing any other item.',
    watch: 'Tap any leaf to light up its path to the root. Dashed amber boxes are the sibling '
        'hashes a verifier needs.',
  ),
  'anchor': StageGuide(
    icon: Icons.link,
    short: 'Anchor',
    what: 'The root is written to the EvidenceRegistry smart contract on Ethereum, next to the '
        'case commitment. The contract can only append.',
    how: [
      'anchorRoot(commitment, root, event_count) is sent from an allow-listed account.',
      'The transaction is mined and the RootAnchored event is read from the receipt.',
      'The latest anchor is read back from the contract and compared with the case root.',
      'If the chain is down, the evidence is kept and anchoring is retried later.',
    ],
    why: 'Someone with full database access can rewrite rows, but cannot rewrite the blockchain. '
        'The anchored root is the outside witness.',
    watch: 'Only the commitment, the root, the count and the time are on the chain: no case id, '
        'file, CID or text.',
  ),
  'verify': StageGuide(
    icon: Icons.verified_outlined,
    short: 'Verify',
    what: 'Everything is checked again from scratch, the way an independent verifier would: '
        'the custody chains, the stored roots, the blockchain, the stored file, and a one-item '
        'disclosure package.',
    how: [
      'Every custody chain is re-hashed; sequence numbers must have no gaps.',
      'Every stored root is recomputed from the events and compared with the chain.',
      'The original is fetched, decrypted (the GCM tag must match) and re-hashed.',
      'A selective-disclosure package for this one item is built and verified on its own.',
    ],
    why: 'A victim can hand over a single item with its proof, and anyone can check it against '
        'the public chain without seeing the rest of the case.',
    watch: 'All the checks must pass. The disclosure card lists exactly what is handed over.',
  ),
  'summary': StageGuide(
    icon: Icons.auto_stories_outlined,
    short: 'Summarizer',
    what: 'A small language model (Phi-4-mini, self-hosted with Ollama) writes a short narrative '
        'summary. Code writes every label and number; guardrails written in code check the '
        'model\'s answer before it can be shown.',
    how: [
      'Code builds the input from stored results; the OCR text is fenced, and phone numbers, '
          'CNICs and e-mails are masked before the model sees anything.',
      'The model runs at temperature 0 with a fixed seed: same input, same text.',
      'Guardrails: exactly two headings, a non-empty summary, no number that is not in the input, '
          'no identifiers, labels phrased as "classified as", and a word limit.',
      'A failed answer is never shown or stored. A passed one is stored encrypted and recorded '
          'as a SUMMARY custody event, which changes the case root.',
    ],
    why: 'The model can help a victim tell their story, but it cannot invent facts, leak '
        'identifiers or present a label as proven.',
    watch: 'The prompt shows the fences and masks; the guardrail list shows what code checked.',
  ),
  'tamper': StageGuide(
    icon: Icons.gpp_maybe_outlined,
    short: 'Tamper test',
    what: 'An attack is staged against the real records, inside a database transaction that is '
        'rolled back at the end, to show that tampering is caught.',
    how: [
      'A file with one byte changed is presented: its SHA-256 no longer matches INGEST.',
      'A naive attacker edits one custody record: the chain re-hash fails.',
      'A careful attacker re-hashes the chain and rewrites every stored root: the database '
          'is fooled, but the roots anchored on Ethereum disagree.',
      'The transaction is rolled back and the case verifies again.',
    ],
    why: 'This is the reason for anchoring: only a witness outside the database can catch an '
        'attacker who controls the database.',
    watch: '"caught" means the system detected the attack. "missed it" is expected only for the '
        'database-only check against the careful attacker.',
  ),
};

StageGuide guideFor(String id) =>
    stageGuides[id] ??
    const StageGuide(
        icon: Icons.circle_outlined, short: '', what: '', how: [], why: '', watch: '');
