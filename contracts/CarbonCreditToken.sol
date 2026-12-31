// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title CarbonCreditToken — fractional carbon-credit token (one batch/vintage)
/// @notice UNAUDITED, TESTNET / EDUCATIONAL USE ONLY. This contract has not
/// been security-audited and must not custody real credits or funds.
/// 1 whole token unit at `decimals` precision represents a fractional claim;
/// `tokensPerCredit` base units == 1 credit (1 tonne CO2e). Retiring burns
/// tokens permanently and emits a certificate event — retired credits can
/// never re-enter circulation. No external dependencies.
contract CarbonCreditToken {
    string public name;
    string public symbol;
    uint8 public constant decimals = 18;
    uint256 public totalSupply;
    uint256 public immutable tokensPerCredit; // base units per 1 credit
    uint256 public immutable vintageYear;
    string public projectId;
    uint256 public totalRetired; // base units burned via retire()
    address public owner;
    address public pendingOwner;
    bool public paused;

    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    mapping(address => bool) public frozen;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner_, address indexed spender, uint256 value);
    event Retired(address indexed holder, uint256 tokens, string beneficiary, string reason);
    event Minted(address indexed to, uint256 tokens);
    event Paused(bool paused);
    event Frozen(address indexed account, bool frozen);
    event OwnershipTransferStarted(address indexed from, address indexed to);
    event OwnershipTransferred(address indexed from, address indexed to);

    modifier onlyOwner() { require(msg.sender == owner, "not owner"); _; }
    modifier whenNotPaused() { require(!paused, "paused"); _; }

    constructor(string memory name_, string memory symbol_, string memory projectId_,
                uint256 vintageYear_, uint256 tokensPerCredit_) {
        require(tokensPerCredit_ > 0, "tokensPerCredit=0");
        name = name_; symbol = symbol_; projectId = projectId_;
        vintageYear = vintageYear_; tokensPerCredit = tokensPerCredit_;
        owner = msg.sender;
    }

    /// @notice Mint tokens for newly issued credits. Owner (registry) only.
    /// @dev Production version should cap supply at verified issuance; the
    /// companion CarbonRegistry records the issuance this mint mirrors.
    function mint(address to, uint256 tokens) external onlyOwner whenNotPaused {
        require(to != address(0), "zero address");
        require(tokens > 0, "zero mint");
        totalSupply += tokens;
        balanceOf[to] += tokens;
        emit Minted(to, tokens);
        emit Transfer(address(0), to, tokens);
    }

    function transfer(address to, uint256 value) external whenNotPaused returns (bool) {
        _transfer(msg.sender, to, value);
        return true;
    }

    function approve(address spender, uint256 value) external returns (bool) {
        require(spender != address(0), "zero address");
        allowance[msg.sender][spender] = value;
        emit Approval(msg.sender, spender, value);
        return true;
    }

    function increaseAllowance(address spender, uint256 added) external returns (bool) {
        require(spender != address(0), "zero address");
        allowance[msg.sender][spender] += added;
        emit Approval(msg.sender, spender, allowance[msg.sender][spender]);
        return true;
    }

    function decreaseAllowance(address spender, uint256 subtracted) external returns (bool) {
        uint256 current = allowance[msg.sender][spender];
        require(current >= subtracted, "allowance underflow");
        allowance[msg.sender][spender] = current - subtracted;
        emit Approval(msg.sender, spender, current - subtracted);
        return true;
    }

    function transferFrom(address from, address to, uint256 value) external whenNotPaused returns (bool) {
        uint256 allowed = allowance[from][msg.sender];
        require(allowed >= value, "insufficient allowance");
        if (allowed != type(uint256).max) allowance[from][msg.sender] = allowed - value;
        _transfer(from, to, value);
        return true;
    }

    /// @notice Permanently retire (burn) tokens against a beneficiary.
    /// The Retired event is the on-chain retirement certificate record.
    function retire(uint256 tokens, string calldata beneficiary, string calldata reason)
        external whenNotPaused
    {
        require(tokens > 0, "zero retire");
        require(bytes(beneficiary).length > 0, "beneficiary required");
        require(!frozen[msg.sender], "frozen");
        require(balanceOf[msg.sender] >= tokens, "insufficient balance");
        balanceOf[msg.sender] -= tokens;
        totalSupply -= tokens;
        totalRetired += tokens;
        emit Retired(msg.sender, tokens, beneficiary, reason);
        emit Transfer(msg.sender, address(0), tokens);
    }

    /// @notice Whole + fractional credits represented by `tokens` (scaled 1e18).
    function creditsOf(address holder) external view returns (uint256 creditsScaled1e18) {
        return (balanceOf[holder] * 1e18) / tokensPerCredit;
    }

    function outstandingCreditsScaled1e18() external view returns (uint256) {
        return (totalSupply * 1e18) / tokensPerCredit;
    }

    function setPaused(bool paused_) external onlyOwner { paused = paused_; emit Paused(paused_); }
    function setFrozen(address account, bool frozen_) external onlyOwner {
        frozen[account] = frozen_; emit Frozen(account, frozen_);
    }

    function transferOwnership(address newOwner) external onlyOwner {
        require(newOwner != address(0), "zero address");
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }
    function acceptOwnership() external {
        require(msg.sender == pendingOwner, "not pending owner");
        emit OwnershipTransferred(owner, pendingOwner);
        owner = pendingOwner; pendingOwner = address(0);
    }

    function _transfer(address from, address to, uint256 value) internal {
        require(to != address(0), "zero address");
        require(!frozen[from] && !frozen[to], "frozen account");
        require(balanceOf[from] >= value, "insufficient balance");
        balanceOf[from] -= value;
        balanceOf[to] += value;
        emit Transfer(from, to, value);
    }
}
