// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {MinimumDepositVault} from "../src/MinimumDepositVault.sol";
import {MockStablecoin} from "../src/MockStablecoin.sol";

contract MinimumDepositVaultTest is Test {
    MockStablecoin internal usdt;
    MinimumDepositVault internal vault;
    address internal owner = address(0xA11CE);
    address internal alice = address(0xB0B);
    address internal bob = address(0xC0C);

    uint256 internal constant MIN = 2_000e6; // $2000 with 6 decimals

    function setUp() public {
        usdt = new MockStablecoin("Mock USDT", "USDT", 6);
        vault = new MinimumDepositVault(address(usdt), 6, MIN, owner);
        usdt.mint(alice, 10_000e6);
        usdt.mint(bob, 10_000e6);
        vm.prank(alice);
        usdt.approve(address(vault), type(uint256).max);
        vm.prank(bob);
        usdt.approve(address(vault), type(uint256).max);
    }

    function test_rejectsBelowMinimum() public {
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(MinimumDepositVault.BelowMinimumDeposit.selector, 1_999e6, MIN));
        vault.deposit(1_999e6);
    }

    function test_depositAndWithdraw() public {
        vm.prank(alice);
        vault.deposit(2_000e6);
        assertEq(vault.getUserBalance(alice), 2_000e6);
        assertEq(vault.getTotalDeposits(), 2_000e6);
        assertEq(vault.getContractBalance(), 2_000e6);
        assertEq(vault.activeDepositors(), 1);

        vm.prank(alice);
        vault.withdraw(500e6);
        assertEq(vault.getUserBalance(alice), 1_500e6);
        assertEq(vault.getTotalWithdrawals(), 500e6);
        assertEq(usdt.balanceOf(alice), 8_500e6);
    }

    function test_withdrawCannotExceedBalance() public {
        vm.prank(alice);
        vault.deposit(2_000e6);
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(MinimumDepositVault.InsufficientBalance.selector, 2_001e6, 2_000e6));
        vault.withdraw(2_001e6);
    }

    function test_pauseBlocksDeposit() public {
        vm.prank(owner);
        vault.pause();
        vm.prank(alice);
        vm.expectRevert();
        vault.deposit(2_000e6);
        vm.prank(owner);
        vault.unpause();
        vm.prank(alice);
        vault.deposit(2_000e6);
        assertEq(vault.getUserBalance(alice), 2_000e6);
    }

    function test_nonOwnerCannotPause() public {
        vm.prank(alice);
        vm.expectRevert();
        vault.pause();
    }

    function test_rejectsWrongTokenRescueOfVaultToken() public {
        vm.prank(alice);
        vault.deposit(2_000e6);
        vm.prank(owner);
        vm.expectRevert(MinimumDepositVault.InvalidToken.selector);
        vault.rescueToken(address(usdt), owner, 1);
    }

    function test_accountingMatchesCustody() public {
        vm.prank(alice);
        vault.deposit(3_000e6);
        vm.prank(bob);
        vault.deposit(2_500e6);
        assertEq(vault.getContractBalance(), usdt.balanceOf(address(vault)));
        assertEq(vault.getUserBalance(alice) + vault.getUserBalance(bob), vault.getContractBalance());
        assertEq(vault.activeDepositors(), 2);
    }
}
