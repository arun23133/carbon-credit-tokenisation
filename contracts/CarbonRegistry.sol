// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title CarbonRegistry — on-chain project / MRV / issuance registry
/// @notice UNAUDITED, TESTNET / EDUCATIONAL USE ONLY. Not security-audited;
/// must not be relied on for real carbon-credit issuance. Records project
/// registration, MRV verification by an independent verifier, and credit
/// issuance per vintage, with a double-issuance guard (one issuance per MRV
/// record). No external dependencies.
contract CarbonRegistry {
    address public owner;
    address public pendingOwner;
    bool public paused;

    struct Project {
        string name; address projectOwner; string country; string methodology;
        uint256 startYear; uint256 bufferBps; bool exists; bool suspended;
    }
    struct MRVRecord {
        bytes32 projectId; uint256 periodStart; uint256 periodEnd;
        uint256 measuredTonnes; address verifier; uint8 status; // 0 submitted 1 verified 2 rejected
        bool exists; bool issued;
    }
    struct Issuance {
        bytes32 projectId; bytes32 mrvId; uint256 vintageYear;
        uint256 issuedCredits; uint256 bufferCredits; address token; bool exists;
    }

    mapping(bytes32 => Project) public projects;
    mapping(bytes32 => MRVRecord) public mrvRecords;
    mapping(bytes32 => Issuance) public issuances;
    /// @notice Approved independent verifiers. Without this role anyone
    /// except the project owner could "verify" an MRV record.
    mapping(address => bool) public isVerifier;
    mapping(bytes32 => bytes32[]) private _projectMrvIds;
    bytes32[] public projectIds;

    event ProjectRegistered(bytes32 indexed projectId, address indexed projectOwner, string name);
    event ProjectSuspended(bytes32 indexed projectId, bool suspended);
    event MRVSubmitted(bytes32 indexed mrvId, bytes32 indexed projectId, uint256 measuredTonnes);
    event MRVVerified(bytes32 indexed mrvId, address indexed verifier, bool approved);
    event CreditsIssued(bytes32 indexed issuanceId, bytes32 indexed projectId,
                        uint256 vintageYear, uint256 issuedCredits, uint256 bufferCredits);
    event Paused(bool paused);
    event VerifierUpdated(address indexed verifier, bool allowed);
    event OwnershipTransferred(address indexed from, address indexed to);

    modifier onlyOwner() { require(msg.sender == owner, "not owner"); _; }
    modifier whenNotPaused() { require(!paused, "paused"); _; }
    constructor() { owner = msg.sender; }

    function registerProject(bytes32 projectId, string calldata name, string calldata country,
                             string calldata methodology, uint256 startYear, uint256 bufferBps)
        external whenNotPaused
    {
        require(projectId != bytes32(0), "zero project id");
        require(!projects[projectId].exists, "project exists");
        require(bufferBps <= 9000, "buffer too high");
        require(bytes(name).length > 0 && bytes(methodology).length > 0, "name/methodology required");
        projects[projectId] = Project(name, msg.sender, country, methodology, startYear, bufferBps, true, false);
        projectIds.push(projectId);
        emit ProjectRegistered(projectId, msg.sender, name);
    }

    function setVerifier(address verifier, bool allowed) external onlyOwner {
        require(verifier != address(0), "zero address");
        isVerifier[verifier] = allowed;
        emit VerifierUpdated(verifier, allowed);
    }

    function setProjectSuspended(bytes32 projectId, bool suspended) external onlyOwner {
        require(projects[projectId].exists, "no project");
        projects[projectId].suspended = suspended;
        emit ProjectSuspended(projectId, suspended);
    }

    function submitMRV(bytes32 mrvId, bytes32 projectId, uint256 periodStart,
                       uint256 periodEnd, uint256 measuredTonnes) external whenNotPaused {
        Project storage p = projects[projectId];
        require(p.exists && !p.suspended, "project not active");
        require(msg.sender == p.projectOwner, "only project owner submits MRV");
        require(!mrvRecords[mrvId].exists, "mrv exists");
        require(periodEnd >= periodStart && measuredTonnes > 0, "bad period/tonnes");
        require(mrvId != bytes32(0), "zero mrv id");
        mrvRecords[mrvId] = MRVRecord(projectId, periodStart, periodEnd, measuredTonnes, address(0), 0, true, false);
        _projectMrvIds[projectId].push(mrvId);
        emit MRVSubmitted(mrvId, projectId, measuredTonnes);
    }

    /// @notice Verify/reject an MRV record. Verifier must be independent of
    /// the project owner — the core MRV integrity rule, enforced on-chain.
    function verifyMRV(bytes32 mrvId, bool approve) external whenNotPaused {
        MRVRecord storage r = mrvRecords[mrvId];
        require(r.exists && r.status == 0, "not pending");
        require(isVerifier[msg.sender], "not an approved verifier");
        require(msg.sender != projects[r.projectId].projectOwner, "verifier not independent");
        if (approve) {
            // Overlapping verified periods = double-counting vector.
            bytes32[] storage ids = _projectMrvIds[r.projectId];
            for (uint256 i = 0; i < ids.length; i++) {
                MRVRecord storage other = mrvRecords[ids[i]];
                if (ids[i] != mrvId && other.status == 1
                    && r.periodStart <= other.periodEnd && other.periodStart <= r.periodEnd) {
                    revert("period overlaps verified MRV (double-counting)");
                }
            }
        }
        r.verifier = msg.sender;
        r.status = approve ? 1 : 2;
        emit MRVVerified(mrvId, msg.sender, approve);
    }

    /// @notice Issue credits from a verified MRV record, withholding the
    /// project's permanence buffer. One issuance per MRV record, ever.
    function issueCredits(bytes32 issuanceId, bytes32 mrvId, uint256 vintageYear, address token)
        external onlyOwner whenNotPaused returns (uint256 issuedCredits, uint256 bufferCredits)
    {
        MRVRecord storage r = mrvRecords[mrvId];
        require(r.exists && r.status == 1, "mrv not verified");
        require(!r.issued, "already issued (double-issuance guard)");
        require(!issuances[issuanceId].exists, "issuance exists");
        Project storage p = projects[r.projectId];
        require(!p.suspended, "project suspended");
        require(vintageYear >= p.startYear, "vintage before project start");
        require(token != address(0), "zero token address");
        // Round the buffer UP so withholding never falls below the stated %.
        bufferCredits = (r.measuredTonnes * p.bufferBps + 9999) / 10000;
        issuedCredits = r.measuredTonnes - bufferCredits;
        r.issued = true;
        issuances[issuanceId] = Issuance(r.projectId, mrvId, vintageYear, issuedCredits, bufferCredits, token, true);
        emit CreditsIssued(issuanceId, r.projectId, vintageYear, issuedCredits, bufferCredits);
    }

    function projectCount() external view returns (uint256) { return projectIds.length; }
    function setPaused(bool paused_) external onlyOwner { paused = paused_; emit Paused(paused_); }
    function transferOwnership(address newOwner) external onlyOwner {
        require(newOwner != address(0), "zero address"); pendingOwner = newOwner;
    }
    function acceptOwnership() external {
        require(msg.sender == pendingOwner, "not pending owner");
        emit OwnershipTransferred(owner, pendingOwner);
        owner = pendingOwner; pendingOwner = address(0);
    }
}
