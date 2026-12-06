// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title EvidenceRegistry
 * @notice Append-only registry of Merkle roots for FardNama cases (ADR-001, sections 6 and 9).
 *
 * What is stored on-chain, and what is not
 *   Only a case COMMITMENT (H(case_id || salt)) and a Merkle ROOT are stored. Never a case id,
 *   a file, a name, a CID or any text. Without the salt (which stays off-chain) nobody can
 *   link a commitment to a case, and the root is a salted hash of opaque custody entries.
 *
 * Rules (they mirror backend/app/services/root_history.py exactly)
 *   - anchors are only ever appended; an existing anchor never changes and cannot be deleted;
 *   - a root that is already anchored for a commitment cannot be anchored again;
 *   - the number of covered events must strictly increase for each commitment, because a
 *     case's leaf list only grows;
 *   - neither the commitment nor the root may be all zeros;
 *   - only an authorised anchorer (the backend's account) can anchor.
 *
 * Time never goes backwards because the timestamp is the block's timestamp.
 */
contract EvidenceRegistry {
    struct Anchor {
        bytes32 root;
        uint64 eventCount;
        uint64 timestamp;
        uint64 blockNumber;
    }

    address public owner;
    mapping(address => bool) public isAnchorer;

    mapping(bytes32 => Anchor[]) private _anchors;
    // commitment => root => (index + 1); zero means "not anchored"
    mapping(bytes32 => mapping(bytes32 => uint256)) private _indexPlusOne;

    event RootAnchored(
        bytes32 indexed commitment,
        uint256 indexed index,
        bytes32 root,
        uint64 eventCount,
        uint64 timestamp
    );
    event AnchorerChanged(address indexed account, bool allowed);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);

    error NotOwner();
    error NotAnchorer();
    error ZeroAddress();
    error ZeroCommitment();
    error ZeroRoot();
    error EventCountMustBePositive();
    error RootAlreadyAnchored();
    error EventCountMustIncrease(uint64 previous, uint64 given);
    error NoSuchAnchor();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    modifier onlyAnchorer() {
        if (!isAnchorer[msg.sender]) revert NotAnchorer();
        _;
    }

    constructor() {
        owner = msg.sender;
        isAnchorer[msg.sender] = true;
        emit OwnershipTransferred(address(0), msg.sender);
        emit AnchorerChanged(msg.sender, true);
    }

    // ---------------------------------------------------------------- writing

    /// @notice Anchor a new root for a case commitment. Returns the index of the new anchor.
    function anchorRoot(bytes32 commitment, bytes32 root, uint64 eventCount)
        external
        onlyAnchorer
        returns (uint256 index)
    {
        if (commitment == bytes32(0)) revert ZeroCommitment();
        if (root == bytes32(0)) revert ZeroRoot();
        if (eventCount == 0) revert EventCountMustBePositive();
        if (_indexPlusOne[commitment][root] != 0) revert RootAlreadyAnchored();

        Anchor[] storage list = _anchors[commitment];
        index = list.length;
        if (index > 0) {
            uint64 previous = list[index - 1].eventCount;
            if (eventCount <= previous) revert EventCountMustIncrease(previous, eventCount);
        }

        uint64 stamp = uint64(block.timestamp);
        list.push(Anchor(root, eventCount, stamp, uint64(block.number)));
        _indexPlusOne[commitment][root] = index + 1;
        emit RootAnchored(commitment, index, root, eventCount, stamp);
    }

    // ---------------------------------------------------------------- reading

    /// @notice How many roots are anchored for this commitment.
    function anchorCount(bytes32 commitment) external view returns (uint256) {
        return _anchors[commitment].length;
    }

    /// @notice The anchor at `index` (0 is the oldest).
    function getAnchor(bytes32 commitment, uint256 index)
        external
        view
        returns (bytes32 root, uint64 eventCount, uint64 timestamp, uint64 blockNumber)
    {
        Anchor[] storage list = _anchors[commitment];
        if (index >= list.length) revert NoSuchAnchor();
        Anchor storage a = list[index];
        return (a.root, a.eventCount, a.timestamp, a.blockNumber);
    }

    /// @notice The newest anchor. Reverts if nothing is anchored for this commitment.
    function latestAnchor(bytes32 commitment)
        external
        view
        returns (
            uint256 index,
            bytes32 root,
            uint64 eventCount,
            uint64 timestamp,
            uint64 blockNumber
        )
    {
        Anchor[] storage list = _anchors[commitment];
        if (list.length == 0) revert NoSuchAnchor();
        index = list.length - 1;
        Anchor storage a = list[index];
        return (index, a.root, a.eventCount, a.timestamp, a.blockNumber);
    }

    /// @notice True if exactly this root was anchored for this commitment.
    function isAnchored(bytes32 commitment, bytes32 root) external view returns (bool) {
        return _indexPlusOne[commitment][root] != 0;
    }

    /// @notice Where a root sits in the commitment's history, if it is anchored.
    function indexOf(bytes32 commitment, bytes32 root)
        external
        view
        returns (bool found, uint256 index)
    {
        uint256 stored = _indexPlusOne[commitment][root];
        if (stored == 0) return (false, 0);
        return (true, stored - 1);
    }

    // ---------------------------------------------------------------- administration

    function setAnchorer(address account, bool allowed) external onlyOwner {
        if (account == address(0)) revert ZeroAddress();
        isAnchorer[account] = allowed;
        emit AnchorerChanged(account, allowed);
    }

    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        emit OwnershipTransferred(owner, newOwner);
        owner = newOwner;
    }
}
