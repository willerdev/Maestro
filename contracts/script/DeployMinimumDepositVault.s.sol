// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Script, console2} from "forge-std/Script.sol";
import {MinimumDepositVault} from "../src/MinimumDepositVault.sol";
import {MockStablecoin} from "../src/MockStablecoin.sol";

/// @notice Deploy vault. Pass TOKEN as official stablecoin address, or empty to mint MockStablecoin (local/test only).
contract DeployMinimumDepositVault is Script {
    function run() external {
        uint256 deployerKey = vm.envUint("DEPLOYER_PRIVATE_KEY");
        address owner = vm.envOr("VAULT_OWNER", vm.addr(deployerKey));
        address token = vm.envOr("TOKEN_ADDRESS", address(0));
        uint8 decimals_ = uint8(vm.envOr("TOKEN_DECIMALS", uint256(6)));
        uint256 minimum = vm.envOr("MINIMUM_DEPOSIT", uint256(2_000) * (10 ** uint256(decimals_)));

        vm.startBroadcast(deployerKey);
        if (token == address(0)) {
            MockStablecoin mock = new MockStablecoin("Mock USDT", "USDT", decimals_);
            token = address(mock);
            console2.log("MockStablecoin", token);
            console2.log("WARNING: mock token - not for production");
        }
        MinimumDepositVault vault = new MinimumDepositVault(token, decimals_, minimum, owner);
        vm.stopBroadcast();

        console2.log("MinimumDepositVault", address(vault));
        console2.log("token", token);
        console2.log("owner", owner);
        console2.log("minimumDeposit", minimum);
        console2.log("decimals", decimals_);
    }
}
