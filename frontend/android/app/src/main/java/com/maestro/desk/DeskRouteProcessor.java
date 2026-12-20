package com.maestro.desk;

import com.getcapacitor.ProcessedRoute;
import com.getcapacitor.RouteProcessor;

public class DeskRouteProcessor implements RouteProcessor {
    @Override
    public ProcessedRoute process(String basePath, String path) {
        ProcessedRoute route = new ProcessedRoute();
        route.setAsset(true);
        route.setIgnoreAssetPath(false);
        route.setPath(map(path));
        return route;
    }

    static String map(String path) {
        if (path == null || path.isEmpty()) return path;
        String mapped = path;
        mapped = rewriteDynamic(mapped, "/accounts/");
        mapped = rewriteDynamic(mapped, "/funds/");
        mapped = rewriteDynamic(mapped, "/pass-props/");
        return mapped;
    }

    private static String rewriteDynamic(String path, String prefix) {
        if (!path.startsWith(prefix)) return path;
        String rest = path.substring(prefix.length());
        if (rest.isEmpty()) return path;
        int slash = rest.indexOf('/');
        String id = slash >= 0 ? rest.substring(0, slash) : rest;
        if (id.isEmpty() || id.equals("new") || id.equals("_") || id.contains(".")) return path;
        String tail = slash >= 0 ? rest.substring(slash) : "";
        return prefix + "_" + tail;
    }
}
