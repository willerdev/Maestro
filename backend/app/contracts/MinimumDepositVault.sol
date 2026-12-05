// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {Pausable} from "@openzeppelin/contracts/utils/Pausable.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

/// @title MinimumDepositVault
/// @notice Custody vault for a single verified ERC-20 stablecoin with a hard minimum deposit.
/// @dev Does not mint yield or invent balances. Accounting never exceeds token custody.
contract MinimumDepositVault is Ownable, Pausable, ReentrancyGuard {
    using SafeERC20 for IERC20;

    IERC20 public immutable token;
    uint8 public immutable tokenDecimals;
    uint256 public immutable minimumDeposit;

    mapping(address => uint256) private _balances;

    uint256 public totalDeposits;
    uint256 public totalWithdrawals;
    uint256 public activeDepositors;

    event Deposit(address indexed account, uint256 amount, uint256 balanceAfter);
    event Withdrawal(address indexed account, uint256 amount, uint256 balanceAfter);
    event Rescue(address indexed token, address indexed to, uint256 amount);

    error InvalidToken();
    error InvalidMinimum();
    error BelowMinimumDeposit(uint256 amount, uint256 minimumDeposit);
    error InsufficientBalance(uint256 requested, uint256 available);
    error ZeroAmount();
    error ZeroAddress();

    constructor(address token_, uint8 tokenDecimals_, uint256 minimumDeposit_, address owner_) Ownable(owner_) {
        if (token_ == address(0) || owner_ == address(0)) revert ZeroAddress();
        if (tokenDecimals_ == 0 || tokenDecimals_ > 18) revert InvalidToken();
        if (minimumDeposit_ == 0) revert InvalidMinimum();
        token = IERC20(token_);
        tokenDecimals = tokenDecimals_;
        minimumDeposit = minimumDeposit_;
    }

    function deposit(uint256 amount) external nonReentrant whenNotPaused {
        if (amount == 0) revert ZeroAmount();
        if (amount < minimumDeposit) revert BelowMinimumDeposit(amount, minimumDeposit);

        uint256 beforeBal = _balances[msg.sender];
        if (beforeBal == 0) {
            unchecked {
                activeDepositors += 1;
            }
        }

        // Pull tokens first so accounting matches custody.
        token.safeTransferFrom(msg.sender, address(this), amount);

        uint256 afterBal = beforeBal + amount;
        _balances[msg.sender] = afterBal;
        totalDeposits += amount;

        emit Deposit(msg.sender, amount, afterBal);
    }

    function withdraw(uint256 amount) external nonReentrant whenNotPaused {
        if (amount == 0) revert ZeroAmount();
        uint256 beforeBal = _balances[msg.sender];
        if (amount > beforeBal) revert InsufficientBalance(amount, beforeBal);

        uint256 afterBal = beforeBal - amount;
        _balances[msg.sender] = afterBal;
        if (beforeBal > 0 && afterBal == 0) {
            unchecked {
                activeDepositors -= 1;
            }
        }
        totalWithdrawals += amount;

        token.safeTransfer(msg.sender, amount);
        emit Withdrawal(msg.sender, amount, afterBal);
    }

    function getUserBalance(address account) external view returns (uint256) {
        return _balances[account];
    }

    function getTotalDeposits() external view returns (uint256) {
        return totalDeposits;
    }

    function getTotalWithdrawals() external view returns (uint256) {
        return totalWithdrawals;
    }

    function getContractBalance() external view returns (uint256) {
        return token.balanceOf(address(this));
    }

    function pause() external onlyOwner {
        _pause();
    }

    function unpause() external onlyOwner {
        _unpause();
    }

    /// @notice Recover unsupported tokens accidentally sent here. Cannot drain the vault token.
    function rescueToken(address tokenAddress, address to, uint256 amount) external onlyOwner {
        if (to == address(0)) revert ZeroAddress();
        if (tokenAddress == address(token)) revert InvalidToken();
        IERC20(tokenAddress).safeTransfer(to, amount);
        emit Rescue(tokenAddress, to, amount);
    }
}
