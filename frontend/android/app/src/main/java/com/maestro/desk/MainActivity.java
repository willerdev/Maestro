package com.maestro.desk;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        bridgeBuilder.setRouteProcessor(new DeskRouteProcessor());
        super.onCreate(savedInstanceState);
    }
}
